"""Unit tests for DocAgent Resource Manager on Apple Silicon."""

import pytest

from docagent.models.gateway.exceptions import ModelRateLimitError, ResourceExhaustionError
from docagent.models.gateway.resource_manager import ResourceManager
from docagent.models.providers.mock import MockProviderAdapter
from docagent.models.registry.models import ModelMetadata, ResourceRequirements


def test_resource_manager_concurrency_bounding() -> None:
    """Verify concurrency semaphore allows within budget and rejects beyond max_concurrent."""
    rm = ResourceManager(max_concurrent_requests=2)
    meta = ModelMetadata(model_id="m1", provider="mock")

    assert rm.active_requests == 0

    with rm.acquire_execution_slot(meta, timeout_seconds=1.0):
        assert rm.active_requests == 1
        with rm.acquire_execution_slot(meta, timeout_seconds=1.0):
            assert rm.active_requests == 2

            # Third request exceeds budget (max=2)
            with (
                pytest.raises(ModelRateLimitError, match="Maximum concurrent model executions"),
                rm.acquire_execution_slot(meta, timeout_seconds=0.05),
            ):
                pass

    assert rm.active_requests == 0
    assert rm.total_requests_served == 2


def test_resource_manager_rejects_model_exceeding_memory_budget() -> None:
    """Verify model requiring more VRAM than Apple Silicon budget is rejected."""
    rm = ResourceManager(max_memory_threshold_mb=12288)  # 12GB max

    huge_meta = ModelMetadata(
        model_id="giant-model-70b",
        provider="mock",
        resource_requirements=ResourceRequirements(estimated_vram_mb=35000),  # 35GB
    )

    with (
        pytest.raises(ResourceExhaustionError, match="exceeding the configured Apple Silicon"),
        rm.acquire_execution_slot(huge_meta),
    ):
        pass


def test_resource_manager_health_caching_and_ttl() -> None:
    """Verify provider health is cached and not queried redundantly within TTL."""
    rm = ResourceManager(health_cache_ttl_seconds=10.0)
    adapter = MockProviderAdapter(provider_name="test_p", is_healthy=True)

    # First call queries adapter
    h1 = rm.get_cached_health("test_p", adapter)
    assert h1.is_healthy

    # Second call returns cached health without re-querying
    adapter.set_healthy(False)
    h2 = rm.get_cached_health("test_p", adapter, force_refresh=False)
    assert h2.is_healthy  # Still cached

    # Force refresh queries adapter immediately
    h3 = rm.get_cached_health("test_p", adapter, force_refresh=True)
    assert not h3.is_healthy  # Now fresh


def test_resource_manager_metrics() -> None:
    """Verify operational utilization metrics."""
    rm = ResourceManager(max_concurrent_requests=3, max_memory_threshold_mb=8192)
    meta = ModelMetadata(model_id="m1", provider="mock")

    with rm.acquire_execution_slot(meta):
        metrics = rm.get_metrics()
        assert metrics["max_concurrent_requests"] == 3
        assert metrics["active_concurrent_requests"] == 1
        assert metrics["max_memory_budget_mb"] == 8192
