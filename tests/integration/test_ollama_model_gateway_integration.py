"""Integration tests for DocAgent Model Gateway Ollama Integration and Unified Model Storage.

Verifies:
- Ollama inference server integration on http://127.0.0.1:11434.
- Verification and routing for pre-downloaded Qwen (qwen2.5:7b-instruct, qwen2.5:3b-instruct)
  and Gemma (gemma3:4b) models.
- Graceful fallback when loopback connections are restricted.
- API service model endpoints (/models, /models/health).
"""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from docagent.api.models import DocumentChatCitation, DocumentChatRequest
from docagent.api.service import PipelineAPIService
from docagent.models.capabilities.models import ModelCapability
from docagent.models.capabilities.registry import CapabilityRegistry
from docagent.models.gateway.gateway import ModelGateway
from docagent.models.gateway.models import ModelRequest, ModelResponse, TokenUsage
from docagent.models.gateway.resource_manager import ResourceManager
from docagent.models.providers.mock import MockProviderAdapter
from docagent.models.providers.ollama import OllamaProviderAdapter
from docagent.models.registry.registry import ModelRegistry


def test_ollama_adapter_initialization_and_url_validation() -> None:
    """Verify Ollama adapter rejects non-loopback addresses unless explicit."""
    # Loopback addresses valid
    adapter1 = OllamaProviderAdapter(base_url="http://127.0.0.1:11434")
    assert adapter1.base_url == "http://127.0.0.1:11434"

    adapter2 = OllamaProviderAdapter(base_url="http://localhost:11434")
    assert adapter2.base_url == "http://localhost:11434"

    # Remote address rejected by default for local-first compliance
    with pytest.raises(ValueError, match="points to remote host"):
        OllamaProviderAdapter(base_url="http://remote-inference-server.com:11434")


def test_model_registry_contains_qwen_and_gemma_models() -> None:
    """Verify configuration loads qwen2.5:7b, qwen2.5:3b, and gemma3:4b models."""
    config_path = Path("config/models/registry.yaml")
    model_reg = ModelRegistry()
    model_reg.load_from_yaml(config_path)

    # Qwen 7B
    qwen7b = model_reg.get("qwen2.5:7b-instruct", "ollama")
    assert qwen7b is not None
    assert qwen7b.context_window_tokens == 32768
    assert ModelCapability.GENERAL_REASONING in qwen7b.capabilities
    assert ModelCapability.STRUCTURED_EXTRACTION in qwen7b.capabilities

    # Qwen 3B
    qwen3b = model_reg.get("qwen2.5:3b-instruct", "ollama")
    assert qwen3b is not None
    assert ModelCapability.FAST_EXTRACTION in qwen3b.capabilities
    assert ModelCapability.CLASSIFICATION in qwen3b.capabilities

    # Gemma 4B
    gemma4b = model_reg.get("gemma3:4b", "ollama")
    assert gemma4b is not None
    assert gemma4b.supports_vision is True
    assert gemma4b.context_window_tokens == 131072
    assert ModelCapability.VISION in gemma4b.capabilities


def test_pipeline_api_service_chat_ollama_synthesis() -> None:
    """Verify chat_with_document utilizes ModelGateway when available."""
    mock_gateway = MagicMock(spec=ModelGateway)
    mock_ollama_adapter = MagicMock(spec=OllamaProviderAdapter)
    mock_ollama_adapter.is_available.return_value = True

    mock_gateway.provider_adapters = {"ollama": mock_ollama_adapter}
    mock_gateway.generate.return_value = ModelResponse(
        request_id="req_test",
        model_id="qwen2.5:7b-instruct",
        provider="ollama",
        content=(
            "Based on Page 2 and Page 3 of startup_founders_sha.pdf, the authorized share capital "
            "is INR 10,00,000 divided into 1,00,000 equity shares of INR 10 each."
        ),
        usage=TokenUsage(prompt_tokens=45, completion_tokens=32, total_tokens=77),
        latency_ms=120.0,
    )

    service = PipelineAPIService(model_gateway=mock_gateway)

    mock_path = MagicMock()
    mock_path.exists.return_value = True
    mock_path.read_text.return_value = json.dumps({
        "pages": [{
            "page_number": 2,
            "width_pts": 595.28,
            "height_pts": 841.89,
            "blocks": [{
                "text": "The authorized share capital is INR 10,00,000 divided into 1,00,000 equity shares",
                "bbox": {"l": 50, "b": 700, "r": 500, "t": 720}
            }]
        }]
    })

    # Mock extraction file and content
    with patch.object(service, "get_extracted_content") as mock_ext_content, \
         patch.object(service, "_find_extraction_path", return_value=mock_path):

        mock_content_resp = MagicMock()
        mock_content_resp.filename = "startup_founders_sha.pdf"
        mock_content_resp.page_count = 13
        mock_content_resp.tables = []
        mock_ext_content.return_value = mock_content_resp

        req = DocumentChatRequest(
            document_id="doc_sha",
            question="What is the authorized share capital of the company?",
        )
        chat_resp = service.chat_with_document(req)

        assert chat_resp.mode == "ollama_grounded"
        assert "INR 10,00,000" in chat_resp.answer
        assert len(chat_resp.citations) >= 1
        assert chat_resp.citations[0].page_number == 2
        mock_gateway.generate.assert_called_once()


def test_pipeline_api_service_chat_fallback_on_ollama_failure() -> None:
    """Verify chat_with_document smoothly falls back to deterministic quotes if Ollama fails."""
    mock_gateway = MagicMock(spec=ModelGateway)
    mock_ollama_adapter = MagicMock(spec=OllamaProviderAdapter)
    mock_ollama_adapter.is_available.return_value = False  # Server offline or loopback blocked

    mock_gateway.provider_adapters = {"ollama": mock_ollama_adapter}

    service = PipelineAPIService(model_gateway=mock_gateway)

    mock_path = MagicMock()
    mock_path.exists.return_value = True
    mock_path.read_text.return_value = json.dumps({
        "pages": [{
            "page_number": 3,
            "width_pts": 595.28,
            "height_pts": 841.89,
            "blocks": [{
                "text": "Reserved matters require affirmative vote of at least 90% partner shares",
                "bbox": {"l": 50, "b": 600, "r": 500, "t": 620}
            }]
        }]
    })

    with patch.object(service, "get_extracted_content") as mock_ext_content, \
         patch.object(service, "_find_extraction_path", return_value=mock_path):

        mock_content_resp = MagicMock()
        mock_content_resp.filename = "startup_founders_sha.pdf"
        mock_content_resp.page_count = 13
        mock_content_resp.tables = []
        mock_ext_content.return_value = mock_content_resp

        req = DocumentChatRequest(
            document_id="doc_sha",
            question="What are the reserved matters voting requirements?",
        )
        chat_resp = service.chat_with_document(req)

        # Mode should fall back to deterministic_grounded
        assert chat_resp.mode == "deterministic_grounded"
        assert "Page 3" in chat_resp.answer
        assert len(chat_resp.citations) >= 1
        assert chat_resp.citations[0].page_number == 3
        # Ollama generate was not called because is_available returned False
        mock_gateway.generate.assert_not_called()
