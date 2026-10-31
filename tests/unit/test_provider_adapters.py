"""Unit tests for Ollama, MLX, and Mock provider adapters."""

import io
import json
import urllib.error
import urllib.request
from collections.abc import Callable
from email.message import Message
from typing import Any

import pytest

from docagent.models.capabilities.models import ModelCapability
from docagent.models.gateway.exceptions import (
    ModelNotFoundError,
    ModelTimeoutError,
    ProviderUnavailableError,
)
from docagent.models.gateway.models import ModelRequest, ModelResponse
from docagent.models.providers.mlx import MLXProviderAdapter
from docagent.models.providers.mock import MockProviderAdapter
from docagent.models.providers.ollama import OllamaProviderAdapter
from docagent.models.registry.models import ModelMetadata


class DummyHTTPResponse:
    def __init__(self, data: bytes, status: int = 200) -> None:
        self.data = data
        self.status = status

    def read(self, amt: int | None = None) -> bytes:
        if amt is not None:
            return self.data[:amt]
        return self.data

    def __enter__(self) -> "DummyHTTPResponse":
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        pass


class DummyOpener(urllib.request.OpenerDirector):
    def __init__(self, handler_fn: Callable[..., Any]) -> None:
        super().__init__()
        self.handler_fn = handler_fn

    def open(self, fullurl: Any, data: Any = None, timeout: float | None = None) -> Any:
        return self.handler_fn(fullurl, timeout)


def test_ollama_provider_health_check_success() -> None:
    """Verify Ollama health check succeeds and parses local model tags."""
    tags_payload = json.dumps(
        {"models": [{"name": "qwen2.5:7b"}, {"name": "nomic-embed:v1"}]}
    ).encode("utf-8")

    def mock_open(req: Any, timeout: float | None = None) -> Any:
        assert "/api/tags" in req.full_url
        return DummyHTTPResponse(tags_payload, status=200)

    adapter = OllamaProviderAdapter(opener=DummyOpener(mock_open))
    health = adapter.check_health()

    assert health.is_healthy
    assert "qwen2.5:7b" in health.available_models
    assert len(health.available_models) == 2
    assert adapter.is_available()


def test_ollama_provider_health_check_failure() -> None:
    """Verify Ollama health check handles connection failure gracefully."""

    def mock_open(req: Any, timeout: float | None = None) -> Any:
        raise urllib.error.URLError("Connection refused")

    adapter = OllamaProviderAdapter(opener=DummyOpener(mock_open))
    health = adapter.check_health()

    assert not health.is_healthy
    assert not adapter.is_available()


def test_ollama_provider_generation_success() -> None:
    """Verify Ollama generation request and response serialization."""
    chat_resp = json.dumps(
        {
            "message": {"role": "assistant", "content": "Analysis completed successfully."},
            "prompt_eval_count": 25,
            "eval_count": 50,
            "done_reason": "stop",
        }
    ).encode("utf-8")

    captured_body: dict[str, Any] = {}

    def mock_open(req: Any, timeout: float | None = None) -> Any:
        nonlocal captured_body
        captured_body = json.loads(req.data.decode("utf-8"))
        return DummyHTTPResponse(chat_resp, status=200)

    adapter = OllamaProviderAdapter(opener=DummyOpener(mock_open))
    meta = ModelMetadata(model_id="qwen2.5:7b", provider="ollama")
    request = ModelRequest(
        capability=ModelCapability.GENERAL_REASONING,
        prompt="Explain liquidity ratio",
        system_prompt="Be concise.",
    )

    response = adapter.generate(request, meta)

    assert response.content == "Analysis completed successfully."
    assert response.usage.prompt_tokens == 25
    assert response.usage.completion_tokens == 50
    assert response.usage.total_tokens == 75
    assert captured_body["model"] == "qwen2.5:7b"
    assert len(captured_body["messages"]) == 2


def test_ollama_provider_handles_http_404_not_found() -> None:
    """Verify Ollama 404 is normalized to ModelNotFoundError."""

    def mock_open(req: Any, timeout: float | None = None) -> Any:
        fp = io.BytesIO(b'{"error": "model not found"}')
        msg = Message()
        msg.add_header("Content-Type", "application/json")
        raise urllib.error.HTTPError(req.full_url, 404, "Not Found", msg, fp)

    adapter = OllamaProviderAdapter(opener=DummyOpener(mock_open))
    meta = ModelMetadata(model_id="missing-model", provider="ollama")
    request = ModelRequest(capability=ModelCapability.GENERAL_REASONING, prompt="Hello")

    with pytest.raises(ModelNotFoundError, match="not found on Ollama"):
        adapter.generate(request, meta)


def test_ollama_provider_handles_timeout() -> None:
    """Verify Ollama timeout is normalized to ModelTimeoutError."""

    def mock_open(req: Any, timeout: float | None = None) -> Any:
        raise TimeoutError("Socket timed out")

    adapter = OllamaProviderAdapter(opener=DummyOpener(mock_open))
    meta = ModelMetadata(model_id="qwen2.5:7b", provider="ollama")
    request = ModelRequest(capability=ModelCapability.GENERAL_REASONING, prompt="Hello")

    with pytest.raises(ModelTimeoutError, match="timed out"):
        adapter.generate(request, meta)


def test_ollama_read_bounded_limits() -> None:
    """Verify _read_bounded detects exact limits, below limit, and over limit without overflow."""
    from docagent.models.providers.ollama import _read_bounded

    # Below limit
    resp_small = io.BytesIO(b"Hello World")
    assert _read_bounded(resp_small, max_bytes=100) == b"Hello World"

    # Exact limit
    resp_exact = io.BytesIO(b"A" * 50)
    assert _read_bounded(resp_exact, max_bytes=50) == b"A" * 50

    # Over limit
    resp_over = io.BytesIO(b"A" * 51)
    with pytest.raises(ProviderUnavailableError, match="exceeded maximum allowable buffer size"):
        _read_bounded(resp_over, max_bytes=50)

    # Empty
    resp_empty = io.BytesIO(b"")
    assert _read_bounded(resp_empty, max_bytes=50) == b""


def test_ollama_oversized_response_raises_provider_unavailable() -> None:
    """Verify oversized Ollama response is rejected before full buffer parsing."""
    oversized_data = b"X" * (10 * 1024 * 1024 + 100)

    def mock_open(req: Any, timeout: float | None = None) -> Any:
        return DummyHTTPResponse(oversized_data)

    adapter = OllamaProviderAdapter(opener=DummyOpener(mock_open))
    meta = ModelMetadata(model_id="qwen2.5:7b", provider="ollama")
    request = ModelRequest(capability=ModelCapability.GENERAL_REASONING, prompt="Hello")

    with pytest.raises(ProviderUnavailableError, match="exceeded maximum allowable buffer size"):
        adapter.generate(request, meta)


def test_mlx_provider_adapter_fallback_and_custom_handler() -> None:
    """Verify MLX provider graceful presence checking and custom generation hook."""
    # When mlx_lm is not present or custom handler provided
    adapter = MLXProviderAdapter()
    health = adapter.check_health()
    # Health check is well-formed regardless of host platform
    assert health.provider_name == "mlx"

    # With injected mock generation function
    meta = ModelMetadata(model_id="mlx-7b", provider="mlx")
    req = ModelRequest(capability=ModelCapability.GENERAL_REASONING, prompt="Test MLX")

    def custom_fn(r: ModelRequest, m: ModelMetadata) -> ModelResponse:
        return ModelResponse(
            request_id=r.request_id,
            model_id=m.model_id,
            provider="mlx",
            content="MLX Metal accelerated output",
        )

    custom_adapter = MLXProviderAdapter(generate_fn=custom_fn)
    assert custom_adapter.is_available()
    resp = custom_adapter.generate(req, meta)
    assert resp.content == "MLX Metal accelerated output"


def test_mock_provider_adapter_simulation() -> None:
    """Verify MockProviderAdapter error and timeout simulation."""
    mock = MockProviderAdapter(default_response="Mock output")
    meta = ModelMetadata(model_id="mock-1", provider="mock")
    req = ModelRequest(capability=ModelCapability.GENERAL_REASONING, prompt="Test")

    # Success
    resp = mock.generate(req, meta)
    assert resp.content == "Mock output"
    assert mock.invocation_count == 1

    # Simulated timeout
    mock.simulate_timeout = True
    with pytest.raises(ModelTimeoutError):
        mock.generate(req, meta)

    # Simulated unavailable
    mock.simulate_timeout = False
    mock.set_healthy(False)
    with pytest.raises(ProviderUnavailableError):
        mock.generate(req, meta)
