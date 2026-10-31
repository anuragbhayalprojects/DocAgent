"""DocAgent Model Registry.

Maintains registered models, validates configuration against typed metadata models,
and provides filtering by capability, provider, and operational status.
"""

from __future__ import annotations

import contextlib
import logging
from pathlib import Path
from threading import RLock
from typing import Any

import yaml

from docagent.models.capabilities.models import ModelCapability
from docagent.models.registry.models import (
    ModelExecutionLimits,
    ModelMetadata,
    ModelStatus,
    ResourceRequirements,
)

logger = logging.getLogger(__name__)


class ModelRegistry:
    """Thread-safe registry for model metadata, operational status, and capability mapping."""

    def __init__(self) -> None:
        self._lock = RLock()
        self._models: dict[tuple[str, str], ModelMetadata] = {}  # (provider, model_id) -> metadata

    def register(self, metadata: ModelMetadata) -> None:
        """Register or update a model's metadata."""
        key = (metadata.provider.lower(), metadata.model_id)
        with self._lock:
            self._models[key] = metadata
        logger.debug(
            "Registered model '%s' under provider '%s' (status: %s)",
            metadata.model_id,
            metadata.provider,
            metadata.status.value,
        )

    def get(self, model_id: str, provider: str | None = None) -> ModelMetadata | None:
        """Retrieve model metadata by ID and optional provider."""
        with self._lock:
            if provider:
                return self._models.get((provider.lower(), model_id))
            # Match by model_id across providers if provider is omitted
            for (_p, m_id), meta in self._models.items():
                if m_id == model_id:
                    return meta
            return None

    def find_by_capability(
        self,
        capability: ModelCapability | str,
        status: ModelStatus | None = None,
    ) -> list[ModelMetadata]:
        """Find models supporting the given capability, optionally filtered by status."""
        if isinstance(capability, str):
            try:
                cap_enum = ModelCapability.from_str(capability)
            except ValueError:
                return []
        else:
            cap_enum = capability

        with self._lock:
            results: list[ModelMetadata] = []
            for meta in self._models.values():
                if cap_enum in meta.capabilities and (status is None or meta.status == status):
                    results.append(meta)
            # Sort by priority rank (lower is higher priority)
            results.sort(key=lambda m: m.priority_rank)
            return results

    def list_models(self) -> list[ModelMetadata]:
        """Return all registered models."""
        with self._lock:
            return list(self._models.values())

    def update_status(self, model_id: str, provider: str, status: ModelStatus) -> bool:
        """Update the operational status of a model."""
        key = (provider.lower(), model_id)
        with self._lock:
            meta = self._models.get(key)
            if meta:
                meta.status = status
                logger.info(
                    "Updated model '%s' (%s) status to %s",
                    model_id,
                    provider,
                    status.value,
                )
                return True
            return False

    def load_from_yaml(self, path: Path | str) -> None:
        """Load registered models from a YAML configuration file.

        Supports both explicit 'models' lists and deriving model registrations from
        preferred_models within 'capabilities'.
        """
        cfg_path = Path(path)
        if not cfg_path.exists():
            raise FileNotFoundError(f"Model registry configuration not found: {cfg_path}")

        with open(cfg_path, encoding="utf-8") as f:
            data: dict[str, Any] = yaml.safe_load(f) or {}

        defaults = data.get("defaults", {})
        default_context = defaults.get("context_window_tokens", 8192)
        default_timeout = float(defaults.get("timeout_seconds", 60.0))

        # 1. Process explicit 'models' section if present
        models_data = data.get("models", [])
        if isinstance(models_data, list):
            for m_item in models_data:
                caps = []
                for c_str in m_item.get("capabilities", []):
                    with contextlib.suppress(ValueError):
                        caps.append(ModelCapability.from_str(c_str))
                res_dict = m_item.get("resource_requirements", {})
                limits_dict = m_item.get("execution_limits", {})
                meta = ModelMetadata(
                    model_id=m_item["model_id"],
                    provider=m_item["provider"],
                    model_version=m_item.get("model_version", "latest"),
                    is_local=m_item.get("is_local", True),
                    capabilities=caps,
                    context_window_tokens=m_item.get("context_window_tokens", default_context),
                    supports_structured_output=m_item.get("supports_structured_output", True),
                    supports_vision=m_item.get("supports_vision", False),
                    supports_streaming=m_item.get("supports_streaming", True),
                    resource_requirements=ResourceRequirements(
                        estimated_vram_mb=res_dict.get("estimated_vram_mb", 0),
                        min_ram_mb=res_dict.get("min_ram_mb", 4096),
                        device=res_dict.get("device", "apple_silicon_gpu"),
                    ),
                    status=ModelStatus(m_item.get("status", "AVAILABLE")),
                    execution_limits=ModelExecutionLimits(
                        max_concurrent_requests=limits_dict.get("max_concurrent_requests", 1),
                        default_timeout_seconds=float(
                            limits_dict.get("default_timeout_seconds", default_timeout)
                        ),
                        max_output_tokens=limits_dict.get("max_output_tokens", 4096),
                    ),
                    priority_rank=m_item.get("priority_rank", 100),
                    description=m_item.get("description", ""),
                    metadata=m_item.get("metadata", {}),
                )
                self.register(meta)

        # 2. Also register preferred models declared under 'capabilities' if not already registered
        capabilities_data = data.get("capabilities", {})
        for cap_key, cap_data in capabilities_data.items():
            try:
                cap_enum = ModelCapability.from_str(cap_key)
            except ValueError:
                continue

            cap_context = cap_data.get("min_context_window", default_context)
            has_vision = "image_input" in cap_data.get("required_features", [])

            for idx, pm in enumerate(cap_data.get("preferred_models", [])):
                provider = pm.get("provider", "").lower()
                m_id = pm.get("model", "")
                if not provider or not m_id:
                    continue

                existing = self.get(m_id, provider)
                if existing:
                    if cap_enum not in existing.capabilities:
                        existing.capabilities.append(cap_enum)
                else:
                    self.register(
                        ModelMetadata(
                            model_id=m_id,
                            provider=provider,
                            capabilities=[cap_enum],
                            context_window_tokens=cap_context,
                            supports_vision=has_vision,
                            priority_rank=(idx + 1) * 10,
                            execution_limits=ModelExecutionLimits(
                                default_timeout_seconds=default_timeout
                            ),
                        )
                    )

        logger.info(
            "ModelRegistry initialized with %d models from %s",
            len(self._models),
            cfg_path,
        )
