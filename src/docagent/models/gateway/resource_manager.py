"""DocAgent Model Resource Manager.

Controls concurrency, memory resource heuristics, and timeouts tailored for
Apple Silicon hardware (e.g. MacBook Air M5 with 16GB unified memory).
"""

from __future__ import annotations

import logging
import time
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from threading import BoundedSemaphore, Lock
from typing import Any

import psutil
import yaml

from docagent.models.gateway.exceptions import ModelRateLimitError, ResourceExhaustionError
from docagent.models.providers.base import BaseProviderAdapter, ProviderHealth
from docagent.models.registry.models import ModelMetadata

logger = logging.getLogger(__name__)


class ResourceManager:
    """Manages concurrency limits, resource heuristics, and health caching for model execution."""

    def __init__(
        self,
        max_concurrent_requests: int = 1,
        max_memory_threshold_mb: int = 12288,  # 12GB max out of 16GB unified memory
        min_available_system_ram_mb: int = 1024,  # Minimum free host RAM
        max_system_ram_usage_percent: float = 95.0,  # Max allowable host memory load
        health_cache_ttl_seconds: float = 15.0,
        enforce_single_heavy_model: bool = True,
    ) -> None:
        self.max_concurrent_requests = max_concurrent_requests
        self.max_memory_threshold_mb = max_memory_threshold_mb
        self.min_available_system_ram_mb = min_available_system_ram_mb
        self.max_system_ram_usage_percent = max_system_ram_usage_percent
        self.health_cache_ttl_seconds = health_cache_ttl_seconds
        self.enforce_single_heavy_model = enforce_single_heavy_model

        self._semaphore = BoundedSemaphore(value=max_concurrent_requests)
        self._active_requests = 0
        self._total_requests_served = 0
        self._lock = Lock()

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
            max_memory_threshold_mb=limits.get("max_memory_threshold_mb", 12288),
            min_available_system_ram_mb=limits.get("min_available_system_ram_mb", 1024),
            max_system_ram_usage_percent=limits.get("max_system_ram_usage_percent", 95.0),
            enforce_single_heavy_model=limits.get("enforce_single_heavy_model", True),
        )

    @property
    def active_requests(self) -> int:
        with self._lock:
            return self._active_requests

    @property
    def total_requests_served(self) -> int:
        with self._lock:
            return self._total_requests_served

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
            if vm.percent > self.max_system_ram_usage_percent:
                raise ResourceExhaustionError(
                    f"System memory usage is critical ({vm.percent:.1f}% > {self.max_system_ram_usage_percent}%). "
                    f"Rejecting new inference to prevent Apple Silicon memory thrashing."
                )
            if avail_mb < self.min_available_system_ram_mb:
                raise ResourceExhaustionError(
                    f"Available system RAM ({avail_mb}MB) is below the configured safety margin "
                    f"({self.min_available_system_ram_mb}MB)."
                )
        except (AttributeError, NotImplementedError):
            pass

    def check_resource_feasibility(self, model: ModelMetadata) -> None:
        """Verify that executing this model does not violate system memory heuristics."""
        req_vram = model.resource_requirements.estimated_vram_mb
        if req_vram > self.max_memory_threshold_mb:
            raise ResourceExhaustionError(
                f"Model '{model.model_id}' requires ~{req_vram}MB VRAM, exceeding "
                f"the configured Apple Silicon safety budget ({self.max_memory_threshold_mb}MB)."
            )
        self.check_system_memory_pressure()

    @contextmanager
    def acquire_execution_slot(
        self, model: ModelMetadata, timeout_seconds: float = 5.0
    ) -> Generator[None]:
        """Context manager acquiring a bounded concurrency slot for model execution."""
        self.check_resource_feasibility(model)

        acquired = self._semaphore.acquire(timeout=timeout_seconds)
        if not acquired:
            raise ModelRateLimitError(
                f"Maximum concurrent model executions ({self.max_concurrent_requests}) reached. "
                "Request rejected to prevent Apple Silicon unified memory thrashing."
            )

        with self._lock:
            self._active_requests += 1

        try:
            yield
        finally:
            self._semaphore.release()
            with self._lock:
                self._active_requests -= 1
                self._total_requests_served += 1

    def get_metrics(self) -> dict[str, Any]:
        """Return operational resource utilization metrics and host memory telemetry."""
        with self._lock:
            metrics = {
                "max_concurrent_requests": self.max_concurrent_requests,
                "active_concurrent_requests": self._active_requests,
                "total_requests_served": self._total_requests_served,
                "max_memory_budget_mb": self.max_memory_threshold_mb,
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
