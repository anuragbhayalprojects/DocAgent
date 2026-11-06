"""DocAgent ResourceManager Runtime Lifecycle and Concurrency Integration Tests.

Validates the 8 runtime and concurrency lifecycle scenarios required for
DocAgent production readiness:
1. Sequential inferences of same heavy model (slot reuse, status cycle, metric increments)
2. Switching heavy models (coordinated unload and load, single-model ceiling)
3. Simultaneous requests for different heavy models (strict serialization, no concurrent loading)
4. Model switch requested while task is actively executing (switch coordinator queues until task finishes)
5. Cancellation / timeout handling during queued switch (semaphore released, no leak)
6. Provider error / unhandled exception inside slot (slot released immediately in finally, no deadlock)
7. Idle unloading / coordinated profile switch (unloads inactive models via callback)
8. Memory pressure limit rejection (ResourceExhaustionError raised before acquisition, clean state)
"""

from __future__ import annotations

import threading
import time
from unittest.mock import MagicMock

import pytest

from docagent.models.gateway.exceptions import ModelRateLimitError, ResourceExhaustionError
from docagent.models.gateway.resource_manager import ResourceManager
from docagent.models.registry.models import (
    ModelExecutionStatus,
    ModelMetadata,
    ModelRuntimeStatus,
    ResourceRequirements,
)


@pytest.fixture
def heavy_model_a() -> ModelMetadata:
    return ModelMetadata(
        model_id="qwen2.5:7b-instruct",
        provider="ollama",
        resource_requirements=ResourceRequirements(estimated_vram_mb=5000),
    )


@pytest.fixture
def heavy_model_b() -> ModelMetadata:
    return ModelMetadata(
        model_id="gemma3:4b",
        provider="ollama",
        resource_requirements=ResourceRequirements(estimated_vram_mb=4000),
    )


@pytest.fixture
def resource_manager() -> ResourceManager:
    return ResourceManager(
        max_concurrent_requests=1,
        max_inference_memory_mb=12288,
        max_model_memory_mb=8192,
        min_system_available_memory_mb=1024,
        max_system_memory_usage_percent=95.0,
        enforce_single_heavy_model=True,
        allow_multiple_loaded_models=False,
        model_switch_timeout_seconds=5.0,
    )


def test_scenario_1_sequential_inferences_same_model(
    resource_manager: ResourceManager, heavy_model_a: ModelMetadata
) -> None:
    """Scenario 1: Sequential inferences of same heavy model reuse slot with proper status lifecycle."""
    assert resource_manager.active_requests == 0
    assert resource_manager.total_requests_served == 0
    assert heavy_model_a.execution_status == ModelExecutionStatus.IDLE

    # First inference execution
    with resource_manager.acquire_execution_slot(heavy_model_a):
        assert resource_manager.active_requests == 1
        assert resource_manager.is_model_executing(heavy_model_a.model_id) is True
        assert heavy_model_a.execution_status == ModelExecutionStatus.EXECUTING
        assert heavy_model_a.runtime_status == ModelRuntimeStatus.LOADED

    assert resource_manager.active_requests == 0
    assert resource_manager.total_requests_served == 1
    assert heavy_model_a.execution_status == ModelExecutionStatus.IDLE
    assert resource_manager.is_model_executing(heavy_model_a.model_id) is False

    # Second sequential inference execution
    with resource_manager.acquire_execution_slot(heavy_model_a):
        assert resource_manager.active_requests == 1
        assert heavy_model_a.execution_status == ModelExecutionStatus.EXECUTING

    assert resource_manager.active_requests == 0
    assert resource_manager.total_requests_served == 2
    assert heavy_model_a.execution_status == ModelExecutionStatus.IDLE


def test_scenario_2_switching_heavy_models_coordinated_unload(
    resource_manager: ResourceManager,
    heavy_model_a: ModelMetadata,
    heavy_model_b: ModelMetadata,
) -> None:
    """Scenario 2: Switching heavy models coordinates unload and load without overlapping execution."""
    unload_calls = []

    def mock_unload(model_id: str) -> bool:
        unload_calls.append(model_id)
        return True

    # Run Model A
    with resource_manager.acquire_execution_slot(heavy_model_a):
        pass

    assert resource_manager.get_metrics()["currently_loaded_model"] == heavy_model_a.model_id

    # Switch from Model A to Model B: unload Model A
    switch_ok = resource_manager.coordinate_model_switch(
        inactive_models=[heavy_model_a.model_id],
        unload_callback=mock_unload,
    )
    assert switch_ok is True
    assert unload_calls == [heavy_model_a.model_id]

    # Run Model B
    with resource_manager.acquire_execution_slot(heavy_model_b):
        assert resource_manager.is_model_executing(heavy_model_b.model_id) is True
        assert resource_manager.is_model_executing(heavy_model_a.model_id) is False

    assert resource_manager.get_metrics()["currently_loaded_model"] == heavy_model_b.model_id


def test_scenario_3_simultaneous_requests_different_models_serialized(
    resource_manager: ResourceManager,
    heavy_model_a: ModelMetadata,
    heavy_model_b: ModelMetadata,
) -> None:
    """Scenario 3: Simultaneous requests for different heavy models are strictly serialized."""
    execution_order = []
    concurrency_violations = []

    def run_model_a():
        with resource_manager.acquire_execution_slot(heavy_model_a, timeout_seconds=5.0):
            execution_order.append("A_START")
            if resource_manager.is_model_executing(heavy_model_b.model_id):
                concurrency_violations.append("B executing during A")
            time.sleep(0.15)
            execution_order.append("A_END")

    def run_model_b():
        time.sleep(0.02)  # Ensure thread A starts first
        with resource_manager.acquire_execution_slot(heavy_model_b, timeout_seconds=5.0):
            execution_order.append("B_START")
            if resource_manager.is_model_executing(heavy_model_a.model_id):
                concurrency_violations.append("A executing during B")
            time.sleep(0.05)
            execution_order.append("B_END")

    t_a = threading.Thread(target=run_model_a)
    t_b = threading.Thread(target=run_model_b)
    t_a.start()
    t_b.start()
    t_a.join()
    t_b.join()

    assert concurrency_violations == []
    assert execution_order == ["A_START", "A_END", "B_START", "B_END"]
    assert resource_manager.active_requests == 0
    assert resource_manager.total_requests_served == 2


def test_scenario_4_model_switch_waits_for_active_task_completion(
    resource_manager: ResourceManager,
    heavy_model_a: ModelMetadata,
) -> None:
    """Scenario 4: Model switch coordinator blocks until executing task completes before unloading."""
    switch_events = []
    task_finished = threading.Event()

    def long_running_task():
        with resource_manager.acquire_execution_slot(heavy_model_a, timeout_seconds=5.0):
            switch_events.append("TASK_STARTED")
            time.sleep(0.2)
            switch_events.append("TASK_FINISHED")
            task_finished.set()

    t = threading.Thread(target=long_running_task)
    t.start()

    time.sleep(0.05)
    assert resource_manager.is_model_executing(heavy_model_a.model_id) is True

    # Initiate switch while task is running
    unloaded_models = []
    switch_success = resource_manager.coordinate_model_switch(
        inactive_models=[heavy_model_a.model_id],
        unload_callback=lambda m: unloaded_models.append(m) or True,
        timeout_seconds=2.0,
    )

    t.join()
    assert switch_success is True
    assert unloaded_models == [heavy_model_a.model_id]
    assert switch_events == ["TASK_STARTED", "TASK_FINISHED"]


def test_scenario_5_cancellation_and_timeout_during_queued_switch(
    resource_manager: ResourceManager,
    heavy_model_a: ModelMetadata,
    heavy_model_b: ModelMetadata,
) -> None:
    """Scenario 5: Timeout/cancellation during queued switch releases slot cleanly without deadlock."""
    holding_slot = threading.Event()
    release_slot = threading.Event()

    def slot_holder():
        with resource_manager.acquire_execution_slot(heavy_model_a, timeout_seconds=2.0):
            holding_slot.set()
            release_slot.wait(timeout=2.0)

    holder_thread = threading.Thread(target=slot_holder)
    holder_thread.start()
    assert holding_slot.wait(timeout=1.0) is True

    # Thread 2 tries to acquire slot for Model B with very short timeout
    with pytest.raises(ModelRateLimitError) as exc_info:
        with resource_manager.acquire_execution_slot(heavy_model_b, timeout_seconds=0.1):
            pass

    assert "Maximum concurrent model executions" in str(exc_info.value) or "Timeout waiting" in str(exc_info.value)

    # Release Thread 1
    release_slot.set()
    holder_thread.join()

    # Verify resource manager is fully clean and allows new acquisition immediately
    assert resource_manager.active_requests == 0
    with resource_manager.acquire_execution_slot(heavy_model_b, timeout_seconds=1.0):
        assert resource_manager.is_model_executing(heavy_model_b.model_id) is True

    assert resource_manager.active_requests == 0


def test_scenario_6_error_and_exception_slot_release(
    resource_manager: ResourceManager,
    heavy_model_a: ModelMetadata,
) -> None:
    """Scenario 6: Unhandled provider exception releases execution slot immediately without leaks."""
    assert resource_manager.active_requests == 0

    with pytest.raises(RuntimeError, match="Simulated provider failure"):
        with resource_manager.acquire_execution_slot(heavy_model_a):
            assert resource_manager.active_requests == 1
            assert heavy_model_a.execution_status == ModelExecutionStatus.EXECUTING
            raise RuntimeError("Simulated provider failure")

    # Verify slot was released despite exception
    assert resource_manager.active_requests == 0
    assert heavy_model_a.execution_status == ModelExecutionStatus.IDLE
    assert resource_manager.is_model_executing(heavy_model_a.model_id) is False

    # Next execution succeeds without blocking
    with resource_manager.acquire_execution_slot(heavy_model_a):
        assert resource_manager.active_requests == 1

    assert resource_manager.active_requests == 0


def test_scenario_7_idle_unloading_coordination(
    resource_manager: ResourceManager,
    heavy_model_a: ModelMetadata,
    heavy_model_b: ModelMetadata,
) -> None:
    """Scenario 7: Idle unloading safely purges inactive models via coordinated switch."""
    unloaded = []

    def unload_fn(model_id: str) -> bool:
        unloaded.append(model_id)
        return True

    # Execute Model A
    with resource_manager.acquire_execution_slot(heavy_model_a):
        pass

    # Coordinate idle unloading of Model A
    ok = resource_manager.coordinate_model_switch(
        inactive_models=[heavy_model_a.model_id, heavy_model_b.model_id],
        unload_callback=unload_fn,
    )
    assert ok is True
    assert heavy_model_a.model_id in unloaded
    assert heavy_model_b.model_id in unloaded


def test_scenario_8_memory_pressure_limit_rejection(
    resource_manager: ResourceManager,
    heavy_model_a: ModelMetadata,
) -> None:
    """Scenario 8: Request rejected when memory heuristic or system pressure limit is violated."""
    # Test model requiring more unified memory than safety budget
    oversized_model = ModelMetadata(
        model_id="huge-model-70b",
        provider="ollama",
        resource_requirements=ResourceRequirements(estimated_vram_mb=32000),
    )

    with pytest.raises(ResourceExhaustionError, match="exceeding the configured Apple Silicon safety budget"):
        with resource_manager.acquire_execution_slot(oversized_model):
            pass

    # Verify state not corrupted
    assert resource_manager.active_requests == 0
    assert resource_manager.is_model_executing("huge-model-70b") is False

    # Test system RAM threshold violation
    strict_rm = ResourceManager(
        max_concurrent_requests=1,
        max_system_memory_usage_percent=0.01,  # 0.01% max RAM usage triggers pressure rejection
    )
    with pytest.raises(ResourceExhaustionError, match="System memory usage is critical"):
        with strict_rm.acquire_execution_slot(heavy_model_a):
            pass

    assert strict_rm.active_requests == 0
