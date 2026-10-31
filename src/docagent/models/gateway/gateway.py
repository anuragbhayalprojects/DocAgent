"""DocAgent Model Gateway.

Central provider-independent interface orchestrating model capability routing,
resource concurrency, structured schema validation, retry policies, and telemetry.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any, TypeVar

from pydantic import BaseModel

from docagent.models.capabilities.models import ModelCapability
from docagent.models.capabilities.registry import CapabilityRegistry
from docagent.models.gateway.exceptions import (
    ModelGatewayError,
    StructuredOutputValidationError,
)
from docagent.models.gateway.models import (
    ModelRequest,
    ModelResponse,
)
from docagent.models.gateway.resource_manager import ResourceManager
from docagent.models.gateway.router import ModelRouter
from docagent.models.gateway.structured import StructuredOutputValidator
from docagent.models.providers.base import BaseProviderAdapter, ProviderHealth
from docagent.models.registry.models import ModelMetadata
from docagent.models.registry.registry import ModelRegistry
from docagent.observability.events import EventRecorder, EventTypes

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)


class ModelGateway:
    """Central provider-independent gateway for capability-based model execution."""

    def __init__(
        self,
        capability_registry: CapabilityRegistry,
        model_registry: ModelRegistry,
        provider_adapters: Mapping[str, BaseProviderAdapter],
        resource_manager: ResourceManager | None = None,
        event_recorder: EventRecorder | None = None,
    ) -> None:
        self.capability_registry = capability_registry
        self.model_registry = model_registry
        self.provider_adapters = dict(provider_adapters)
        self.resource_manager = resource_manager or ResourceManager()
        self.event_recorder = event_recorder
        self.router = ModelRouter(
            capability_registry=self.capability_registry,
            model_registry=self.model_registry,
            provider_adapters=self.provider_adapters,
        )

    def register_provider(self, adapter: BaseProviderAdapter) -> None:
        """Register a new provider adapter and make it available to the router."""
        self.provider_adapters[adapter.provider_name.lower()] = adapter
        self.router.register_provider(adapter)
        logger.info("Registered provider adapter '%s' in ModelGateway", adapter.provider_name)

    def check_health(self, force_refresh: bool = False) -> dict[str, ProviderHealth]:
        """Perform health checks across all registered provider adapters."""
        health_results: dict[str, ProviderHealth] = {}
        for name, adapter in self.provider_adapters.items():
            health = self.resource_manager.get_cached_health(
                name, adapter, force_refresh=force_refresh
            )
            health_results[name] = health
        return health_results

    def list_available_models(
        self, capability: ModelCapability | str | None = None
    ) -> list[ModelMetadata]:
        """List registered models, optionally filtered by supported capability."""
        if capability:
            return self.model_registry.find_by_capability(capability)
        return self.model_registry.list_models()

    def generate(
        self,
        request: ModelRequest,
        task_id: str = "SYSTEM",
        correlation_id: str | None = None,
    ) -> ModelResponse:
        """Route and execute a model invocation request with structured validation and retries."""
        cap_str = (
            request.capability.value
            if isinstance(request.capability, ModelCapability)
            else str(request.capability)
        )

        # 1. Telemetry: Model Request Initiated
        if self.event_recorder:
            self.event_recorder.record(
                task_id=task_id,
                event_type=EventTypes.MODEL_REQUEST_INITIATED,
                payload={
                    "request_id": request.request_id,
                    "capability": cap_str,
                    "has_schema": request.response_schema is not None,
                    "max_tokens": request.max_tokens,
                    "temperature": request.temperature,
                },
                correlation_id=correlation_id,
            )

        # 2. Deterministic Routing
        try:
            model_meta, adapter, routing_decision = self.router.route(request)
        except Exception as e:
            if self.event_recorder:
                self.event_recorder.record(
                    task_id=task_id,
                    event_type=EventTypes.MODEL_EXECUTION_FAILED,
                    payload={
                        "request_id": request.request_id,
                        "capability": cap_str,
                        "error_code": getattr(e, "error_code", "ROUTING_FAILED"),
                        "error_message": str(e),
                    },
                    correlation_id=correlation_id,
                )
            raise

        # 3. Telemetry: Model Selected
        if self.event_recorder:
            self.event_recorder.record(
                task_id=task_id,
                event_type=EventTypes.MODEL_SELECTED,
                payload={
                    "request_id": request.request_id,
                    "capability": cap_str,
                    "selected_model": model_meta.model_id,
                    "selected_provider": model_meta.provider,
                    "fallback_occurred": routing_decision.fallback_occurred,
                    "reason": routing_decision.reason,
                },
                correlation_id=correlation_id,
            )

        # 4. Bounded Execution & Structured Output Validation Loop
        attempts = 0
        max_attempts = max(1, request.max_retries + 1)
        current_request = request

        last_error: Exception | None = None

        while attempts < max_attempts:
            attempts += 1
            try:
                # Concurrency bounding on Apple Silicon
                with self.resource_manager.acquire_execution_slot(model_meta):
                    if self.event_recorder:
                        self.event_recorder.record(
                            task_id=task_id,
                            event_type=EventTypes.PROVIDER_INVOCATION_STARTED,
                            payload={
                                "request_id": request.request_id,
                                "model_id": model_meta.model_id,
                                "provider": model_meta.provider,
                            },
                            correlation_id=correlation_id,
                        )

                    # Provider execution
                    response = adapter.generate(current_request, model_meta)
                    response.routing_decision = routing_decision

                    if self.event_recorder:
                        self.event_recorder.record(
                            task_id=task_id,
                            event_type=EventTypes.PROVIDER_INVOCATION_COMPLETED,
                            payload={
                                "request_id": request.request_id,
                                "model_id": model_meta.model_id,
                                "provider": model_meta.provider,
                                "duration_ms": response.latency_ms,
                                "prompt_tokens": response.usage.prompt_tokens,
                                "completion_tokens": response.usage.completion_tokens,
                                "total_tokens": response.usage.total_tokens,
                            },
                            correlation_id=correlation_id,
                        )

                # Validate structured response if schema specified
                if request.response_schema is not None:
                    schema_cls = request.response_schema
                    try:
                        validated_obj, _ = StructuredOutputValidator.parse_and_validate(
                            text=response.content,
                            schema=schema_cls,
                        )
                        response.structured_data = validated_obj

                        if self.event_recorder:
                            self.event_recorder.record(
                                task_id=task_id,
                                event_type=EventTypes.RESPONSE_VALIDATION_COMPLETED,
                                payload={
                                    "request_id": request.request_id,
                                    "schema_name": schema_cls.__name__,
                                    "is_valid": True,
                                },
                                correlation_id=correlation_id,
                            )
                        return response

                    except StructuredOutputValidationError as val_err:
                        last_error = val_err
                        if self.event_recorder:
                            self.event_recorder.record(
                                task_id=task_id,
                                event_type=EventTypes.RESPONSE_VALIDATION_COMPLETED,
                                payload={
                                    "request_id": request.request_id,
                                    "schema_name": schema_cls.__name__,
                                    "is_valid": False,
                                    "error": str(val_err),
                                },
                                correlation_id=correlation_id,
                            )

                        if attempts < max_attempts:
                            logger.warning(
                                "Structured output validation failed (attempt %d/%d). "
                                "Retrying with schema repair hint.",
                                attempts,
                                max_attempts,
                            )
                            if self.event_recorder:
                                self.event_recorder.record(
                                    task_id=task_id,
                                    event_type=EventTypes.MODEL_RETRY_TRIGGERED,
                                    payload={
                                        "request_id": request.request_id,
                                        "attempt": attempts,
                                        "max_retries": request.max_retries,
                                        "reason": f"Structured validation failed: {val_err}",
                                    },
                                    correlation_id=correlation_id,
                                )

                            # Prepare retry request with schema feedback
                            repair_prompt = (
                                f"{request.prompt}\n\n"
                                f"PREVIOUS ATTEMPT FAILED SCHEMA VALIDATION:\n"
                                f"{val_err.message}\n"
                                f"Respond ONLY with valid JSON conforming to the requested schema."
                            )
                            current_request = request.model_copy(update={"prompt": repair_prompt})
                            continue
                        raise val_err

                # Non-structured response
                return response

            except ModelGatewayError as mge:
                last_error = mge
                # Only retry on structured validation errors; other errors re-raise immediately
                if not isinstance(mge, StructuredOutputValidationError):
                    if self.event_recorder:
                        self.event_recorder.record(
                            task_id=task_id,
                            event_type=EventTypes.MODEL_EXECUTION_FAILED,
                            payload={
                                "request_id": request.request_id,
                                "capability": cap_str,
                                "model_id": model_meta.model_id,
                                "provider": model_meta.provider,
                                "error_code": mge.error_code,
                                "error_message": mge.message,
                            },
                            correlation_id=correlation_id,
                        )
                    raise
                if attempts >= max_attempts:
                    if self.event_recorder:
                        self.event_recorder.record(
                            task_id=task_id,
                            event_type=EventTypes.MODEL_EXECUTION_FAILED,
                            payload={
                                "request_id": request.request_id,
                                "capability": cap_str,
                                "model_id": model_meta.model_id,
                                "provider": model_meta.provider,
                                "error_code": mge.error_code,
                                "error_message": mge.message,
                            },
                            correlation_id=correlation_id,
                        )
                    raise

            except Exception as e:
                last_error = e
                logger.error("Unexpected error during model execution: %s", e, exc_info=True)
                if self.event_recorder:
                    self.event_recorder.record(
                        task_id=task_id,
                        event_type=EventTypes.MODEL_EXECUTION_FAILED,
                        payload={
                            "request_id": request.request_id,
                            "capability": cap_str,
                            "model_id": model_meta.model_id,
                            "provider": model_meta.provider,
                            "error_code": "UNEXPECTED_ERROR",
                            "error_message": str(e),
                        },
                        correlation_id=correlation_id,
                    )
                raise ModelGatewayError(f"Model execution failed: {e}") from e

        if last_error:
            raise last_error
        raise ModelGatewayError("Model execution terminated without a response")

    def generate_text(
        self,
        capability: ModelCapability | str,
        prompt: str,
        system_prompt: str | None = None,
        task_id: str = "SYSTEM",
        correlation_id: str | None = None,
        **kwargs: Any,
    ) -> str:
        """Convenience method to generate plain text using capability routing."""
        req = ModelRequest(
            capability=capability,
            prompt=prompt,
            system_prompt=system_prompt,
            **kwargs,
        )
        resp = self.generate(req, task_id=task_id, correlation_id=correlation_id)
        return resp.content

    def generate_structured(
        self,
        capability: ModelCapability | str,
        prompt: str,
        schema: type[T],
        system_prompt: str | None = None,
        task_id: str = "SYSTEM",
        correlation_id: str | None = None,
        **kwargs: Any,
    ) -> T:
        """Generate and return a strictly validated Pydantic model instance."""
        req = ModelRequest(
            capability=capability,
            prompt=prompt,
            system_prompt=system_prompt,
            response_schema=schema,
            **kwargs,
        )
        resp = self.generate(req, task_id=task_id, correlation_id=correlation_id)
        if resp.structured_data is None:
            raise StructuredOutputValidationError(
                f"Model response did not contain structured data for schema '{schema.__name__}'",
                raw_content=resp.content,
            )
        return resp.structured_data  # type: ignore[no-any-return]
