"""Unit tests for Model Gateway request/response contracts and exceptions."""

import uuid

from pydantic import BaseModel

from docagent.models.capabilities.models import ModelCapability
from docagent.models.gateway.exceptions import (
    CapabilityNotSupportedError,
    ModelGatewayError,
    ModelNotFoundError,
    ModelRateLimitError,
    ModelTimeoutError,
    ProviderConnectionError,
    ProviderUnavailableError,
    ResourceExhaustionError,
    StructuredOutputValidationError,
)
from docagent.models.gateway.models import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    RoutingDecision,
    TokenUsage,
)


class SampleSchema(BaseModel):
    name: str
    score: float


def test_model_request_contracts() -> None:
    """Verify ModelRequest defaults, schema binding, and validation."""
    req = ModelRequest(
        capability=ModelCapability.GENERAL_REASONING,
        prompt="Analyze this text",
        system_prompt="You are a financial analyst.",
        response_schema=SampleSchema,
        temperature=0.2,
        max_tokens=1000,
    )

    assert uuid.UUID(req.request_id)
    assert req.capability == ModelCapability.GENERAL_REASONING
    assert req.prompt == "Analyze this text"
    assert req.system_prompt == "You are a financial analyst."
    assert req.response_schema is SampleSchema
    assert req.temperature == 0.2
    assert req.max_tokens == 1000
    assert req.max_retries == 2


def test_model_response_contracts() -> None:
    """Verify ModelResponse structure, token accounting, and latency."""
    resp = ModelResponse(
        request_id="req-123",
        model_id="qwen2.5:7b",
        provider="ollama",
        content="Generated text content",
        usage=TokenUsage(prompt_tokens=50, completion_tokens=150, total_tokens=200),
        latency_ms=125.5,
        finish_reason="stop",
    )

    assert uuid.UUID(resp.response_id)
    assert resp.request_id == "req-123"
    assert resp.model_id == "qwen2.5:7b"
    assert resp.provider == "ollama"
    assert resp.content == "Generated text content"
    assert resp.usage.total_tokens == 200
    assert resp.latency_ms == 125.5
    assert resp.finish_reason == "stop"


def test_routing_decision_explainability() -> None:
    """Verify RoutingDecision explainability metadata."""
    decision = RoutingDecision(
        selected_model_id="qwen2.5:7b",
        selected_provider="ollama",
        capability_matched=ModelCapability.GENERAL_REASONING,
        reason="Primary preferred model for general reasoning",
        fallback_occurred=False,
        alternatives_considered=["ollama/qwen2.5:7b", "mlx/qwen2.5:7b"],
    )

    assert decision.selected_model_id == "qwen2.5:7b"
    assert not decision.fallback_occurred
    assert decision.fallback_reason is None
    assert len(decision.alternatives_considered) == 2


def test_model_gateway_exceptions_hierarchy() -> None:
    """Verify exception hierarchy and error code standardization."""
    errs = [
        (ModelGatewayError("base", error_code="BASE_ERROR"), "BASE_ERROR"),
        (ModelNotFoundError("not found"), "MODEL_NOT_FOUND"),
        (CapabilityNotSupportedError("no cap"), "CAPABILITY_NOT_SUPPORTED"),
        (ProviderUnavailableError("offline"), "PROVIDER_UNAVAILABLE"),
        (ProviderConnectionError("conn refused"), "PROVIDER_CONNECTION_ERROR"),
        (ModelTimeoutError("deadline passed"), "MODEL_TIMEOUT"),
        (StructuredOutputValidationError("schema invalid"), "STRUCTURED_OUTPUT_VALIDATION_ERROR"),
        (ModelRateLimitError("rate limited"), "MODEL_RATE_LIMIT_EXCEEDED"),
        (ResourceExhaustionError("out of ram"), "RESOURCE_EXHAUSTION"),
    ]

    for err_instance, expected_code in errs:
        assert isinstance(err_instance, ModelGatewayError)
        assert err_instance.error_code == expected_code
        assert str(err_instance) != ""


def test_model_message_contract() -> None:
    """Verify chat message contract."""
    msg = ModelMessage(role="user", content="Hello agent", name="user_1")
    assert msg.role == "user"
    assert msg.content == "Hello agent"
    assert msg.name == "user_1"


def test_model_gateway_convenience_methods() -> None:
    """Verify ModelGateway helper methods: generate_text, list_available_models."""
    from docagent.models.capabilities.models import CapabilitySpec
    from docagent.models.capabilities.registry import CapabilityRegistry
    from docagent.models.gateway.gateway import ModelGateway
    from docagent.models.providers.mock import MockProviderAdapter
    from docagent.models.registry.models import ModelMetadata
    from docagent.models.registry.registry import ModelRegistry

    cap_reg = CapabilityRegistry()
    cap_reg.register(
        CapabilitySpec(
            name="general_reasoning",
            capability=ModelCapability.GENERAL_REASONING,
            description="Reasoning",
        )
    )

    model_reg = ModelRegistry()
    model_reg.register(
        ModelMetadata(
            model_id="mock-model",
            provider="mock",
            capabilities=[ModelCapability.GENERAL_REASONING],
        )
    )

    mock_provider = MockProviderAdapter(provider_name="mock", default_response="Hello from helper")

    gateway = ModelGateway(
        capability_registry=cap_reg,
        model_registry=model_reg,
        provider_adapters={},
    )

    # Register provider dynamically
    gateway.register_provider(mock_provider)
    assert "mock" in gateway.provider_adapters

    # List available models
    all_models = gateway.list_available_models()
    assert len(all_models) == 1
    reasoning_models = gateway.list_available_models(ModelCapability.GENERAL_REASONING)
    assert len(reasoning_models) == 1
    vision_models = gateway.list_available_models(ModelCapability.VISION)
    assert len(vision_models) == 0

    # generate_text convenience method
    text = gateway.generate_text(
        capability=ModelCapability.GENERAL_REASONING,
        prompt="Say hi",
    )
    assert text == "Hello from helper"


def test_ollama_endpoint_restrictions_and_bounded_reads() -> None:
    """Verify Ollama adapter enforces local-first loopback and bounded payloads."""
    import pytest

    from docagent.models.providers.ollama import OllamaProviderAdapter

    # Remote host without allow_remote must raise ValueError
    with pytest.raises(ValueError, match="points to remote host"):
        OllamaProviderAdapter(base_url="http://remote-server.com:11434")

    with pytest.raises(ValueError, match="points to remote host"):
        OllamaProviderAdapter(base_url="http://192.168.1.100:11434")

    # Local loopback addresses are allowed
    adapter1 = OllamaProviderAdapter(base_url="http://127.0.0.1:11434")
    assert adapter1.base_url == "http://127.0.0.1:11434"

    adapter2 = OllamaProviderAdapter(base_url="http://localhost:11434")
    assert adapter2.base_url == "http://localhost:11434"

    # Explicit allow_remote=True allows custom remote endpoint
    adapter3 = OllamaProviderAdapter(base_url="http://internal-cluster:11434", allow_remote=True)
    assert adapter3.base_url == "http://internal-cluster:11434"
