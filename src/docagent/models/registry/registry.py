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
    CapabilityValidationStatus,
    ModelActivationStatus,
    ModelCompatibilityStatus,
    ModelExecutionLimits,
    ModelExecutionStatus,
    ModelInstallationStatus,
    ModelLifecycleState,
    ModelMetadata,
    ModelProfile,
    ModelRuntimeStatus,
    ModelStatus,
    ResourceRequirements,
)

logger = logging.getLogger(__name__)


class ModelRegistry:
    """Thread-safe registry for model metadata, operational status, and capability mapping."""

    def __init__(self) -> None:
        self._lock = RLock()
        self._models: dict[tuple[str, str], ModelMetadata] = {}  # (provider, model_id) -> metadata
        self._aliases: dict[str, str] = {}  # alias -> canonical_model_id
        self._profiles: dict[str, ModelProfile] = {}  # profile_id -> ModelProfile
        self._active_profile_id: str = "local_balanced"

    def register_alias(self, alias: str, canonical_id: str) -> None:
        """Register a model tag alias mapping to a canonical model identifier."""
        with self._lock:
            self._aliases[alias] = canonical_id
            # Also attach alias to canonical model metadata if present
            for meta in self._models.values():
                if meta.model_id == canonical_id and alias not in meta.aliases:
                    meta.aliases.append(alias)
        logger.debug("Registered model alias '%s' -> '%s'", alias, canonical_id)

    def resolve_alias(self, model_id: str) -> str:
        """Resolve a model alias to its canonical identifier."""
        with self._lock:
            return self._aliases.get(model_id, model_id)

    def register_profile(self, profile: ModelProfile) -> None:
        """Register an AI inference activation profile."""
        with self._lock:
            self._profiles[profile.profile_id] = profile
        logger.debug("Registered model profile '%s' (primary: %s)", profile.profile_id, profile.primary_llm)

    def set_active_profile(self, profile_id: str) -> ModelProfile:
        """Activate a model profile and update model activation states."""
        with self._lock:
            if profile_id not in self._profiles:
                available = list(self._profiles.keys())
                raise ValueError(
                    f"Model profile '{profile_id}' not found in registry. Available profiles: {available}"
                )
            self._active_profile_id = profile_id
            profile = self._profiles[profile_id]

            # Resolve canonical active model IDs
            active_canonicals = {self.resolve_alias(m) for m in profile.active_models}
            active_canonicals.update(profile.active_models)

            for meta in self._models.values():
                is_active = (
                    meta.model_id in active_canonicals
                    or self.resolve_alias(meta.model_id) in active_canonicals
                    or any(a in active_canonicals for a in meta.aliases)
                )
                if meta.installation_status == ModelInstallationStatus.NOT_INSTALLED:
                    # Non-installed models remain disabled and unavailable
                    meta.is_active = False
                    meta.activation_status = ModelActivationStatus.DISABLED
                    meta.lifecycle_state = ModelLifecycleState.UNAVAILABLE
                elif is_active:
                    meta.is_active = True
                    meta.activation_status = ModelActivationStatus.ENABLED
                    meta.lifecycle_state = ModelLifecycleState.ACTIVE
                else:
                    meta.is_active = False
                    meta.activation_status = ModelActivationStatus.DISABLED
                    meta.lifecycle_state = ModelLifecycleState.INACTIVE

            logger.info("Switched active model profile to '%s' (primary LLM: %s)", profile_id, profile.primary_llm)
            return profile

    def get_active_profile(self) -> ModelProfile | None:
        """Return the currently active ModelProfile."""
        with self._lock:
            return self._profiles.get(self._active_profile_id)

    def list_profiles(self) -> list[ModelProfile]:
        """Return all registered model activation profiles."""
        with self._lock:
            return list(self._profiles.values())

    def register(self, metadata: ModelMetadata) -> None:
        """Register or update a model's metadata."""
        key = (metadata.provider.lower(), metadata.model_id)
        with self._lock:
            # Check aliases that map to this model
            for alias, canon in self._aliases.items():
                if canon == metadata.model_id and alias not in metadata.aliases:
                    metadata.aliases.append(alias)
            # Inherit active state from active profile if one exists
            active_prof = self._profiles.get(self._active_profile_id)
            if active_prof:
                active_set = {self.resolve_alias(m) for m in active_prof.active_models}
                active_set.update(active_prof.active_models)
                metadata.is_active = (metadata.model_id in active_set)
                metadata.lifecycle_state = (
                    ModelLifecycleState.ACTIVE if metadata.is_active else ModelLifecycleState.INACTIVE
                )
            self._models[key] = metadata
        logger.debug(
            "Registered model '%s' under provider '%s' (status: %s, active: %s)",
            metadata.model_id,
            metadata.provider,
            metadata.status.value,
            metadata.is_active,
        )

    def get(self, model_id: str, provider: str | None = None) -> ModelMetadata | None:
        """Retrieve model metadata by ID (resolving aliases) and optional provider."""
        canonical_id = self.resolve_alias(model_id)
        with self._lock:
            if provider:
                res = self._models.get((provider.lower(), canonical_id))
                if res:
                    return res
                return self._models.get((provider.lower(), model_id))
            # Match by model_id across providers if provider is omitted
            for (_p, m_id), meta in self._models.items():
                if m_id == canonical_id or m_id == model_id:
                    return meta
            return None

    def find_by_capability(
        self,
        capability: ModelCapability | str,
        status: ModelStatus | None = None,
        only_active: bool = False,
    ) -> list[ModelMetadata]:
        """Find models supporting the given capability, optionally filtered by status and active profile."""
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
                    if only_active and not meta.is_active:
                        continue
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
                m_status_str = m_item.get("status", "AVAILABLE")
                inst_status = (
                    ModelInstallationStatus.NOT_INSTALLED
                    if m_status_str == "UNAVAILABLE"
                    else ModelInstallationStatus(m_item.get("installation_status", "INSTALLED"))
                )
                compat_status = (
                    ModelCompatibilityStatus.NOT_VERIFIED
                    if m_status_str == "UNAVAILABLE"
                    else ModelCompatibilityStatus(m_item.get("compatibility_status", "SUPPORTED"))
                )
                act_status = (
                    ModelActivationStatus.DISABLED
                    if m_status_str == "UNAVAILABLE"
                    else ModelActivationStatus(m_item.get("activation_status", "ENABLED"))
                )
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
                    status=ModelStatus(m_status_str),
                    installation_status=inst_status,
                    compatibility_status=compat_status,
                    activation_status=act_status,
                    runtime_status=ModelRuntimeStatus(m_item.get("runtime_status", "UNLOADED")),
                    execution_status=ModelExecutionStatus(m_item.get("execution_status", "IDLE")),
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
                    capability_evaluations=m_item.get("capability_evaluations", {}),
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

        # 3. Check for nearby model_aliases.yaml
        alias_file = cfg_path.parent / "model_aliases.yaml"
        if alias_file.exists():
            self.load_aliases_from_yaml(alias_file)

        # 4. Check for nearby model_profiles.yaml
        profile_file = cfg_path.parent / "model_profiles.yaml"
        if profile_file.exists():
            self.load_profiles_from_yaml(profile_file)

        # 5. Check for nearby capability_mapping.yaml to attach evaluations
        cap_file = cfg_path.parent / "capability_mapping.yaml"
        if cap_file.exists():
            self.load_evaluations_from_yaml(cap_file)

        logger.info(
            "ModelRegistry initialized with %d models from %s",
            len(self._models),
            cfg_path,
        )

    def load_aliases_from_yaml(self, path: Path | str) -> None:
        """Load model tag aliases from YAML configuration."""
        alias_path = Path(path)
        if not alias_path.exists():
            return
        with open(alias_path, encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        aliases_dict = data.get("aliases", {})
        for alias, canon in aliases_dict.items():
            self.register_alias(alias, canon)
        logger.info("Loaded %d model aliases from %s", len(aliases_dict), alias_path)

    def load_profiles_from_yaml(self, path: Path | str) -> None:
        """Load AI inference activation profiles from YAML configuration."""
        prof_path = Path(path)
        if not prof_path.exists():
            return
        with open(prof_path, encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        default_prof = data.get("default_profile", "local_balanced")
        profiles_dict = data.get("profiles", {})
        for pid, pdata in profiles_dict.items():
            profile = ModelProfile(
                profile_id=pid,
                name=pdata.get("name", pid),
                description=pdata.get("description", ""),
                primary_llm=pdata.get("primary_llm", "qwen2.5:7b-instruct"),
                active_models=pdata.get("active_models", []),
                inactive_models=pdata.get("inactive_models", []),
                active_processors=pdata.get("active_processors", []),
                inactive_processors=pdata.get("inactive_processors", []),
                max_concurrent_inferences=pdata.get("max_concurrent_inferences", 1),
                idle_unload_timeout_seconds=pdata.get("idle_unload_timeout_seconds", 300),
                keep_alive=pdata.get("keep_alive", "5m"),
            )
            self.register_profile(profile)

        if default_prof in self._profiles:
            self.set_active_profile(default_prof)
        elif self._profiles:
            first_key = next(iter(self._profiles))
            self.set_active_profile(first_key)
        logger.info("Loaded %d model profiles from %s (active: %s)", len(profiles_dict), prof_path, self._active_profile_id)

    def load_evaluations_from_yaml(self, path: Path | str) -> None:
        """Load capability evaluation matrix from YAML and attach to registered models."""
        cap_path = Path(path)
        if not cap_path.exists():
            return
        with open(cap_path, encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        evals_dict = data.get("capability_evaluations", {})
        with self._lock:
            for model_id_key, caps_map in evals_dict.items():
                canonical = self.resolve_alias(model_id_key)
                for meta in self._models.values():
                    if meta.model_id in (model_id_key, canonical):
                        meta.capability_evaluations.update(caps_map)
        logger.info("Loaded capability evaluations for %d models from %s", len(evals_dict), cap_path)
