"""Integration tests for DocAgent Model Gateway, Capability Registry, and Telemetry."""

import json
from pathlib import Path

import pytest
from pydantic import BaseModel, Field

from docagent.agent_core.domain import Task, TaskObjective, TaskStatus
from docagent.models.capabilities.models import ModelCapability
from docagent.models.capabilities.registry import CapabilityRegistry
from docagent.models.gateway.exceptions import (
    StructuredOutputValidationError,
)
from docagent.models.gateway.gateway import ModelGateway
from docagent.models.gateway.models import ModelRequest, ModelResponse
from docagent.models.gateway.resource_manager import ResourceManager
from docagent.models.providers.mock import MockProviderAdapter
from docagent.models.registry.models import ModelMetadata
from docagent.models.registry.registry import ModelRegistry
from docagent.observability.events import EventRecorder, EventTypes
from docagent.persistence.sqlite_repository import SQLiteTaskRepository

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent

GatewayFixture = tuple[ModelGateway, SQLiteTaskRepository, MockProviderAdapter, MockProviderAdapter]


def make_task(repo: SQLiteTaskRepository, task_id: str) -> None:
    """Helper to persist parent task satisfying SQLite foreign key constraints."""
    task = Task(
        task_id=task_id,
        objective=TaskObjective(description="Test model gateway task"),
        status=TaskStatus.RUNNING,
    )
    repo.save_task(task)


class DocumentAnalysisSchema(BaseModel):
    document_title: str
    page_count: int = Field(ge=1)
    key_findings: list[str]
    confidence_score: float = Field(ge=0.0, le=1.0)


@pytest.fixture
def integrated_gateway(tmp_path: Path) -> GatewayFixture:
    # Setup repository and observability
    db_path = tmp_path / "test_gateway.db"
    repo = SQLiteTaskRepository(db_path=db_path)
    recorder = EventRecorder(repository=repo)

    # Setup registries from authoritative YAML
    config_path = PROJECT_ROOT / "config" / "models" / "registry.yaml"
    cap_reg = CapabilityRegistry()
    cap_reg.load_from_yaml(config_path)

    model_reg = ModelRegistry()
    model_reg.load_from_yaml(config_path)

    # Setup mock providers for testing
    ollama_mock = MockProviderAdapter(
        provider_name="ollama",
        default_response="Default Ollama response",
    )
    mlx_mock = MockProviderAdapter(
        provider_name="mlx",
        default_response="Default MLX response",
    )

    gateway = ModelGateway(
        capability_registry=cap_reg,
        model_registry=model_reg,
        provider_adapters={"ollama": ollama_mock, "mlx": mlx_mock},
        resource_manager=ResourceManager(max_concurrent_requests=2),
        event_recorder=recorder,
    )

    return gateway, repo, ollama_mock, mlx_mock


def test_gateway_text_generation_and_telemetry(integrated_gateway: GatewayFixture) -> None:
    """Verify plain text generation through gateway with full telemetry recording."""
    gateway, repo, ollama_mock, _ = integrated_gateway
    make_task(repo, "task-test-01")
    ollama_mock.default_response = "Executive document summary."

    resp = gateway.generate(
        ModelRequest(
            capability=ModelCapability.GENERAL_REASONING,
            prompt="Summarize the annual report.",
        ),
        task_id="task-test-01",
    )

    assert resp.content == "Executive document summary."
    assert resp.model_id in ("qwen2.5:7b-instruct", "qwen2.5:7b-instruct-q4_K_M")
    assert resp.provider == "ollama"
    assert resp.routing_decision is not None
    assert not resp.routing_decision.fallback_occurred

    # Verify audit events persisted in SQLite
    events = repo.get_events("task-test-01")
    event_types = [e.event_type for e in events]

    assert EventTypes.MODEL_REQUEST_INITIATED in event_types
    assert EventTypes.MODEL_SELECTED in event_types
    assert EventTypes.PROVIDER_INVOCATION_STARTED in event_types
    assert EventTypes.PROVIDER_INVOCATION_COMPLETED in event_types


def test_gateway_structured_generation_success(integrated_gateway: GatewayFixture) -> None:
    """Verify structured output validation and schema binding."""
    gateway, repo, ollama_mock, _ = integrated_gateway
    make_task(repo, "task-test-02")

    valid_payload = {
        "document_title": "Quarterly Financial Report Q3",
        "page_count": 42,
        "key_findings": ["Revenue increased 14%", "Operating margin expanded"],
        "confidence_score": 0.95,
    }
    ollama_mock.default_response = f"```json\n{json.dumps(valid_payload)}\n```"

    result = gateway.generate_structured(
        capability=ModelCapability.STRUCTURED_EXTRACTION,
        prompt="Extract key metrics",
        schema=DocumentAnalysisSchema,
        task_id="task-test-02",
    )

    assert isinstance(result, DocumentAnalysisSchema)
    assert result.document_title == "Quarterly Financial Report Q3"
    assert result.page_count == 42
    assert len(result.key_findings) == 2
    assert result.confidence_score == 0.95

    # Check telemetry validation event
    events = repo.get_events("task-test-02")
    val_events = [e for e in events if e.event_type == EventTypes.RESPONSE_VALIDATION_COMPLETED]
    assert len(val_events) == 1
    assert val_events[0].payload.get("is_valid") is True


def test_gateway_structured_generation_retry_and_recovery(
    integrated_gateway: GatewayFixture,
) -> None:
    """Verify that a malformed JSON response triggers schema repair retry and recovers."""
    gateway, repo, ollama_mock, _ = integrated_gateway
    make_task(repo, "task-test-03")

    valid_payload = {
        "document_title": "Audit Report",
        "page_count": 10,
        "key_findings": ["All controls effective"],
        "confidence_score": 0.99,
    }

    call_count = 0

    def mock_flaky_generator(req: ModelRequest, meta: ModelMetadata) -> ModelResponse:
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            # First attempt: invalid JSON
            return ModelResponse(
                request_id=req.request_id,
                model_id=meta.model_id,
                provider=meta.provider,
                content="Not valid JSON at all: {broken...",
            )
        # Second attempt: valid JSON
        return ModelResponse(
            request_id=req.request_id,
            model_id=meta.model_id,
            provider=meta.provider,
            content=json.dumps(valid_payload),
        )

    ollama_mock.custom_handler = mock_flaky_generator

    result = gateway.generate_structured(
        capability=ModelCapability.STRUCTURED_EXTRACTION,
        prompt="Extract metrics",
        schema=DocumentAnalysisSchema,
        task_id="task-test-03",
    )

    assert result.document_title == "Audit Report"
    assert call_count == 2

    # Check telemetry
    events = repo.get_events("task-test-03")
    retry_events = [e for e in events if e.event_type == EventTypes.MODEL_RETRY_TRIGGERED]
    assert len(retry_events) == 1
    assert retry_events[0].payload.get("attempt") == 1


def test_gateway_structured_generation_exhausts_retries_and_fails(
    integrated_gateway: GatewayFixture,
) -> None:
    """Verify that persistent schema failure exhausts retries and raises error."""
    gateway, repo, ollama_mock, _ = integrated_gateway
    make_task(repo, "task-test-04")
    ollama_mock.default_response = "Never valid json"

    with pytest.raises(StructuredOutputValidationError, match="not valid JSON"):
        gateway.generate_structured(
            capability=ModelCapability.STRUCTURED_EXTRACTION,
            prompt="Extract metrics",
            schema=DocumentAnalysisSchema,
            max_retries=1,
            task_id="task-test-04",
        )

    events = repo.get_events("task-test-04")
    fail_events = [e for e in events if e.event_type == EventTypes.MODEL_EXECUTION_FAILED]
    assert len(fail_events) == 1


def test_gateway_fallback_routing_integration(integrated_gateway: GatewayFixture) -> None:
    """Verify gateway falls back to secondary provider when primary is unavailable."""
    gateway, repo, ollama_mock, mlx_mock = integrated_gateway
    make_task(repo, "task-test-05")
    ollama_mock.set_healthy(False)
    mlx_mock.default_response = "MLX fallback response"

    resp = gateway.generate(
        ModelRequest(
            capability=ModelCapability.GENERAL_REASONING,
            prompt="Plan document workflow",
        ),
        task_id="task-test-05",
    )

    assert resp.provider == "mlx"
    assert resp.content == "MLX fallback response"
    assert resp.routing_decision is not None
    assert resp.routing_decision.fallback_occurred is True


def test_gateway_health_check_integration(integrated_gateway: GatewayFixture) -> None:
    """Verify gateway health check aggregates provider statuses."""
    gateway, _, ollama_mock, mlx_mock = integrated_gateway
    health_map = gateway.check_health(force_refresh=True)

    assert "ollama" in health_map
    assert "mlx" in health_map
    assert health_map["ollama"].is_healthy is True
    assert health_map["mlx"].is_healthy is True


def test_gateway_qwen_and_gemma_model_routing(integrated_gateway: GatewayFixture) -> None:
    """Verify explicit routing to qwen2.5:7b-instruct and gemma3:4b from registry."""
    gateway, repo, ollama_mock, _ = integrated_gateway
    make_task(repo, "task-test-qwen-gemma")

    # 1. Preferred model: qwen2.5:7b-instruct
    ollama_mock.default_response = "Qwen 7B direct response"
    resp_qwen = gateway.generate(
        ModelRequest(
            capability=ModelCapability.GENERAL_REASONING,
            prompt="Analyze balance sheet",
            preferred_model="qwen2.5:7b-instruct",
            preferred_provider="ollama",
        ),
        task_id="task-test-qwen-gemma",
    )
    assert resp_qwen.model_id == "qwen2.5:7b-instruct"
    assert resp_qwen.provider == "ollama"
    assert resp_qwen.content == "Qwen 7B direct response"

    # 2. Preferred model: gemma3:4b
    ollama_mock.default_response = "Gemma 4B direct response"
    resp_gemma = gateway.generate(
        ModelRequest(
            capability=ModelCapability.GENERAL_REASONING,
            prompt="Analyze page layout",
            preferred_model="gemma3:4b",
            preferred_provider="ollama",
        ),
        task_id="task-test-qwen-gemma",
    )
    assert resp_gemma.model_id == "gemma3:4b"
    assert resp_gemma.provider == "ollama"
    assert resp_gemma.content == "Gemma 4B direct response"

    # 3. Vision capability defaults to gemma3:4b in Ollama
    resp_vision = gateway.generate(
        ModelRequest(
            capability=ModelCapability.VISION,
            prompt="Inspect image",
            metadata={"features": ["image"]},
        ),
        task_id="task-test-qwen-gemma",
    )
    assert resp_vision.model_id == "gemma3:4b"
    assert resp_vision.provider == "ollama"

