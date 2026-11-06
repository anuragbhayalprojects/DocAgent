"""DocAgent Model Resource Manager.

Controls concurrency, memory resource heuristics, and timeouts tailored for
Apple Silicon hardware (e.g. MacBook Air M5 with 16GB unified memory).
"""

from __future__ import annotations

import logging
import time
from collections import defaultdict
from collections.abc import Callable, Generator
from contextlib import contextmanager
from pathlib import Path
from threading import BoundedSemaphore, Condition, Lock
from typing import Any

import psutil
import yaml

from docagent.models.gateway.exceptions import ModelRateLimitError, ResourceExhaustionError
from docagent.models.providers.base import BaseProviderAdapter, ProviderHealth
from docagent.models.registry.models import (
    ModelExecutionStatus,
    ModelMetadata,
    ModelRuntimeStatus,
)

logger = logging.getLogger(__name__)


class ResourceManager:
    """Manages concurrency limits, unified memory heuristics, and health caching for model execution."""

    def __init__(
        self,
        max_concurrent_requests: int = 1,
        max_inference_memory_mb: int = 12288,  # 12GB total inference safety budget in unified memory
        max_model_memory_mb: int = 8192,  # 8GB single model footprint ceiling
        min_system_available_memory_mb: int = 2048,  # 2GB minimum free host unified RAM
        max_system_memory_usage_percent: float = 85.0,  # Max allowable host memory load percentage
        health_cache_ttl_seconds: float = 15.0,
        enforce_single_heavy_model: bool = True,
        allow_multiple_loaded_models: bool = False,
        model_switch_timeout_seconds: float = 30.0,
        # Backward compatibility aliases
        max_memory_threshold_mb: int | None = None,
        min_available_system_ram_mb: int | None = None,
        max_system_ram_usage_percent: float | None = None,
    ) -> None:
        self.max_concurrent_requests = max_concurrent_requests
        self.max_inference_memory_mb = max_memory_threshold_mb or max_inference_memory_mb
        self.max_model_memory_mb = max_model_memory_mb
        self.min_system_available_memory_mb = min_available_system_ram_mb or min_system_available_memory_mb
        self.max_system_memory_usage_percent = max_system_ram_usage_percent or max_system_memory_usage_percent
        self.health_cache_ttl_seconds = health_cache_ttl_seconds
        self.enforce_single_heavy_model = enforce_single_heavy_model
        self.allow_multiple_loaded_models = allow_multiple_loaded_models
        self.model_switch_timeout_seconds = model_switch_timeout_seconds

        # Backward compatibility property accessors
        self.max_memory_threshold_mb = self.max_inference_memory_mb
        self.min_available_system_ram_mb = self.min_system_available_memory_mb
        self.max_system_ram_usage_percent = self.max_system_memory_usage_percent

        self._semaphore = BoundedSemaphore(value=max_concurrent_requests)
        self._active_requests = 0
        self._total_requests_served = 0
        self._lock = Lock()
        self._switch_condition = Condition(self._lock)

        self._active_executing_models: set[str] = set()
        self._executing_counts: dict[str, int] = defaultdict(int)
        self._currently_loaded_model: str | None = None

        self._health_cache: dict[
            str, tuple[float, ProviderHealth]
        ] = {}  # provider -> (timestamp, health)

    @classmethod
    def from_yaml(cls, path: Path | str = "config/resources/resource_policy.yaml") -> ResourceManager:
        """Create a ResourceManager instance from YAML policy configuration."""
        p = Path(path)
        if not p.exists():
            return cls()
        with open(p, encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        limits = data.get("limits", {})
        return cls(
            max_concurrent_requests=limits.get("max_concurrent_heavy_inferences", 1),
            max_inference_memory_mb=limits.get(
                "max_inference_memory_mb", limits.get("max_memory_threshold_mb", 12288)
            ),
            max_model_memory_mb=limits.get("max_model_memory_mb", 8192),
            min_system_available_memory_mb=limits.get(
                "min_system_available_memory_mb", limits.get("min_available_system_ram_mb", 2048)
            ),
            max_system_memory_usage_percent=limits.get(
                "max_system_memory_usage_percent", limits.get("max_system_ram_usage_percent", 85.0)
            ),
            enforce_single_heavy_model=limits.get("enforce_single_heavy_model", True),
            allow_multiple_loaded_models=limits.get("allow_multiple_loaded_models", False),
            model_switch_timeout_seconds=limits.get("model_switch_timeout_seconds", 30.0),
        )

    @property
    def active_requests(self) -> int:
        with self._lock:
            return self._active_requests

    @property
    def total_requests_served(self) -> int:
        with self._lock:
            return self._total_requests_served

    def is_model_executing(self, model_id: str) -> bool:
        """Return True if the specified model is currently actively computing in an execution slot."""
        with self._lock:
            return model_id in self._active_executing_models

    def is_any_model_executing(self) -> bool:
        """Return True if any model is currently actively computing in an execution slot."""
        with self._lock:
            return len(self._active_executing_models) > 0

    def get_cached_health(
        self, provider_name: str, adapter: BaseProviderAdapter, force_refresh: bool = False
    ) -> ProviderHealth:
        """Return cached provider health if valid, or query adapter and update cache."""
        now = time.perf_counter()
        with self._lock:
            cached = self._health_cache.get(provider_name.lower())
            if cached and not force_refresh:
                cached_time, health = cached
                if (now - cached_time) < self.health_cache_ttl_seconds:
                    return health

        # Fetch fresh health outside lock to avoid blocking other threads
        fresh_health = adapter.check_health()
        with self._lock:
            self._health_cache[provider_name.lower()] = (now, fresh_health)
        return fresh_health

    def clear_health_cache(self) -> None:
        """Clear cached provider health entries."""
        with self._lock:
            self._health_cache.clear()

    def check_system_memory_pressure(self) -> None:
        """Inspect actual host system RAM and raise error if system is under critical memory pressure."""
        try:
            vm = psutil.virtual_memory()
            avail_mb = vm.available // (1024 * 1024)
            if vm.percent > self.max_system_memory_usage_percent:
                raise ResourceExhaustionError(
                    f"System memory usage is critical ({vm.percent:.1f}% > {self.max_system_memory_usage_percent}%). "
                    f"Rejecting new inference to prevent Apple Silicon memory thrashing."
                )
            if avail_mb < self.min_system_available_memory_mb:
                raise ResourceExhaustionError(
                    f"Available system RAM ({avail_mb}MB) is below the configured safety margin "
                    f"({self.min_system_available_memory_mb}MB)."
                )
        except (AttributeError, NotImplementedError):
            pass

    def check_resource_feasibility(self, model: ModelMetadata) -> None:
        """Verify that executing this model does not violate system memory heuristics."""
        req_memory = model.resource_requirements.estimated_vram_mb
        if req_memory > self.max_inference_memory_mb:
            raise ResourceExhaustionError(
                f"Model '{model.model_id}' requires ~{req_memory}MB unified memory, exceeding "
                f"the configured Apple Silicon safety budget ({self.max_inference_memory_mb}MB)."
            )
        self.check_system_memory_pressure()

    @contextmanager
    def acquire_execution_slot(
        self, model: ModelMetadata, timeout_seconds: float = 5.0
    ) -> Generator[None]:
        """Context manager acquiring a bounded concurrency slot for model execution.
        
        Coordinates single-heavy-model constraints on 16GB Apple Silicon:
        Queues if another model is currently executing.
        """
        self.check_resource_feasibility(model)

        acquired = self._semaphore.acquire(timeout=timeout_seconds)
        if not acquired:
            raise ModelRateLimitError(
                f"Maximum concurrent model executions ({self.max_concurrent_requests}) reached. "
                "Request rejected to prevent Apple Silicon unified memory thrashing."
            )

        start_time = time.perf_counter()
        with self._switch_condition:
            # If simultaneous heavy models are disallowed, wait until no other model is executing
            if self.enforce_single_heavy_model and not self.allow_multiple_loaded_models:
                while any(m != model.model_id for m in self._active_executing_models):
                    remaining = timeout_seconds - (time.perf_counter() - start_time)
                    if remaining <= 0:
                        self._semaphore.release()
                        raise ModelRateLimitError(
                            f"Timeout waiting for executing model to complete before loading '{model.model_id}'."
                        )
                    self._switch_condition.wait(timeout=remaining)

            self._active_requests += 1
            self._active_executing_models.add(model.model_id)
            self._executing_counts[model.model_id] += 1
            model.execution_status = ModelExecutionStatus.EXECUTING
            model.runtime_status = ModelRuntimeStatus.LOADED
            self._currently_loaded_model = model.model_id

        try:
            yield
        finally:
            self._semaphore.release()
            with self._switch_condition:
                self._active_requests -= 1
                self._total_requests_served += 1
                self._executing_counts[model.model_id] -= 1
                if self._executing_counts[model.model_id] <= 0:
                    self._active_executing_models.discard(model.model_id)
                model.execution_status = ModelExecutionStatus.IDLE
                self._switch_condition.notify_all()

    def coordinate_model_switch(
        self,
        inactive_models: list[str],
        unload_callback: Callable[[str], bool] | None = None,
        timeout_seconds: float | None = None,
    ) -> bool:
        """Coordinate a model profile switch by ensuring active executions finish before unloading."""
        timeout = timeout_seconds if timeout_seconds is not None else self.model_switch_timeout_seconds
        start_time = time.perf_counter()

        with self._switch_condition:
            # Wait until none of the models to be unloaded are actively executing
            while any(m in self._active_executing_models for m in inactive_models):
                remaining = timeout - (time.perf_counter() - start_time)
                if remaining <= 0:
                    logger.warning(
                        "Timeout (%ss) waiting for executing models %s to finish before profile switch",
                        timeout,
                        inactive_models,
                    )
                    return False
                self._switch_condition.wait(timeout=remaining)

            # Models to unload are now idle: trigger unloads safely
            if unload_callback:
                for inactive_model in inactive_models:
                    try:
                        unload_callback(inactive_model)
                    except Exception as e:
                        logger.warning("Error unloading model '%s': %s", inactive_model, e)

            self._switch_condition.notify_all()
            return True

    def get_metrics(self) -> dict[str, Any]:
        """Return operational resource utilization metrics and host memory telemetry."""
        with self._lock:
            metrics = {
                "max_concurrent_requests": self.max_concurrent_requests,
                "active_concurrent_requests": self._active_requests,
                "total_requests_served": self._total_requests_served,
                "max_memory_budget_mb": self.max_inference_memory_mb,
                "max_inference_memory_mb": self.max_inference_memory_mb,
                "max_model_memory_mb": self.max_model_memory_mb,
                "min_system_available_memory_mb": self.min_system_available_memory_mb,
                "allow_multiple_loaded_models": self.allow_multiple_loaded_models,
                "enforce_single_heavy_model": self.enforce_single_heavy_model,
                "active_executing_models": list(self._active_executing_models),
                "currently_loaded_model": self._currently_loaded_model,
            }
        try:
            vm = psutil.virtual_memory()
            proc = psutil.Process()
            metrics.update(
                {
                    "system_total_ram_mb": vm.total // (1024 * 1024),
                    "system_available_ram_mb": vm.available // (1024 * 1024),
                    "system_ram_usage_percent": vm.percent,
                    "process_rss_mb": proc.memory_info().rss // (1024 * 1024),
                }
            )
        except Exception:
            pass
        return metrics
