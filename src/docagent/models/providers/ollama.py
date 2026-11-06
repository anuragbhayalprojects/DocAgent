"""DocAgent Ollama Provider Adapter.

Local HTTP provider adapter interfacing with an Ollama daemon (default: http://127.0.0.1:11434)
using standard library HTTP networking without external dependencies.
"""

from __future__ import annotations

import json
import logging
import os
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

import yaml

from docagent.models.gateway.exceptions import (
    ModelNotFoundError,
    ModelTimeoutError,
    ProviderConnectionError,
    ProviderUnavailableError,
)
from docagent.models.gateway.models import (
    ModelRequest,
    ModelResponse,
    TokenUsage,
)
from docagent.models.providers.base import BaseProviderAdapter, ProviderHealth
from docagent.models.registry.models import ModelMetadata

logger = logging.getLogger(__name__)


MAX_RESPONSE_BYTES = 10 * 1024 * 1024  # 10MB safety boundary


def _read_bounded(resp: Any, max_bytes: int = MAX_RESPONSE_BYTES) -> bytes:
    """Read from response stream with upper byte boundary."""
    try:
        raw = resp.read(max_bytes + 1)
    except TypeError:
        raw = resp.read()
    raw_bytes: bytes = (
        bytes(raw) if isinstance(raw, (bytes, bytearray)) else str(raw).encode("utf-8")
    )
    if len(raw_bytes) > max_bytes:
        limit_mb = max(1, max_bytes // (1024 * 1024))
        raise ProviderUnavailableError(
            f"Response exceeded maximum allowable buffer size ({limit_mb}MB)"
        )
    return raw_bytes


class OllamaProviderAdapter(BaseProviderAdapter):
    """Adapter for local Ollama instances over HTTP."""

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:11434",
        timeout_seconds: float = 60.0,
        opener: urllib.request.OpenerDirector | None = None,
        allow_remote: bool = False,
    ) -> None:
        super().__init__(provider_name="ollama")
        self.base_url = base_url.rstrip("/")
        self.default_timeout = timeout_seconds
        self._opener = opener or urllib.request.build_opener()

        # Enforce local-first network boundary (1C-L03)
        parsed = urllib.parse.urlparse(self.base_url)
        hostname = (parsed.hostname or "").lower()
        if not allow_remote and hostname not in {"127.0.0.1", "localhost", "::1"}:
            raise ValueError(
                f"Ollama base_url '{base_url}' points to remote host '{hostname}'. "
                "Local-first architecture requires loopback address (127.0.0.1 / localhost) "
                "unless allow_remote=True is explicitly granted."
            )

    @classmethod
    def from_yaml(
        cls, path: Path | str = "config/inference/providers.yaml"
    ) -> OllamaProviderAdapter:
        """Instantiate an OllamaProviderAdapter from providers.yaml configuration."""
        p = Path(path)
        base_url = os.getenv("DOCAGENT_OLLAMA_BASE_URL", "http://127.0.0.1:11434")
        timeout_seconds = 60.0
        allow_remote = False

        if p.exists():
            try:
                with open(p, encoding="utf-8") as f:
                    data = yaml.safe_load(f) or {}
                ollama_cfg = data.get("providers", {}).get("ollama", {})
                if "base_url" in ollama_cfg and not os.getenv("DOCAGENT_OLLAMA_BASE_URL"):
                    base_url = ollama_cfg["base_url"]
                timeout_seconds = float(ollama_cfg.get("default_timeout_seconds", 60.0))
                allow_remote = bool(ollama_cfg.get("allow_remote", False))
            except Exception as e:
                logger.warning("Failed reading providers config from %s: %s", p, e)

        return cls(
            base_url=base_url,
            timeout_seconds=timeout_seconds,
            allow_remote=allow_remote,
        )

    def check_health(self) -> ProviderHealth:
        """Query /api/tags to verify daemon responsiveness and enumerate local models."""
        url = f"{self.base_url}/api/tags"
        start_time = time.perf_counter()
        req = urllib.request.Request(url, method="GET")

        try:
            with self._opener.open(req, timeout=5.0) as resp:
                latency_ms = (time.perf_counter() - start_time) * 1000.0
                if resp.status == 200:
                    raw_bytes = _read_bounded(resp)
                    payload = json.loads(raw_bytes.decode("utf-8"))
                    models = [m.get("name", "") for m in payload.get("models", []) if m.get("name")]

                    # Check running (loaded) models via /api/ps
                    running_models = self.list_running_models()
                    running_names = [m.get("name", "") for m in running_models if m.get("name")]

                    return ProviderHealth(
                        provider_name=self.provider_name,
                        is_healthy=True,
                        latency_ms=latency_ms,
                        available_models=models,
                        details={
                            "endpoint": url,
                            "model_count": len(models),
                            "running_models": running_names,
                            "loaded_count": len(running_names),
                        },
                    )
                return ProviderHealth(
                    provider_name=self.provider_name,
                    is_healthy=False,
                    latency_ms=latency_ms,
                    details={"status_code": resp.status},
                )
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            latency_ms = (time.perf_counter() - start_time) * 1000.0
            return ProviderHealth(
                provider_name=self.provider_name,
                is_healthy=False,
                latency_ms=latency_ms,
                details={"error": str(e)},
            )

    def list_running_models(self) -> list[dict[str, Any]]:
        """Query /api/ps to enumerate models currently loaded in Apple Silicon VRAM."""
        url = f"{self.base_url}/api/ps"
        req = urllib.request.Request(url, method="GET")
        try:
            with self._opener.open(req, timeout=2.0) as resp:
                if resp.status == 200:
                    raw_bytes = _read_bounded(resp)
                    payload = json.loads(raw_bytes.decode("utf-8"))
                    return payload.get("models", [])
        except Exception as e:
            logger.debug("Failed querying /api/ps on Ollama: %s", e)
        return []

    def unload_model(self, model_name: str) -> bool:
        """Instruct Ollama daemon to immediately unload a model from memory using keep_alive: 0."""
        url = f"{self.base_url}/api/generate"
        payload = {"model": model_name, "keep_alive": 0}
        body_bytes = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=body_bytes,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with self._opener.open(req, timeout=5.0) as resp:
                return resp.status == 200
        except Exception as e:
            logger.warning("Failed unloading model '%s' from Ollama: %s", model_name, e)
            return False

    def is_available(self) -> bool:
        """Check whether the Ollama server is currently reachable."""
        health = self.check_health()
        return health.is_healthy

    def generate(self, request: ModelRequest, model_metadata: ModelMetadata) -> ModelResponse:
        """Dispatch a generation request to the Ollama /api/chat endpoint."""
        url = f"{self.base_url}/api/chat"
        timeout = (
            request.timeout_seconds
            or model_metadata.execution_limits.default_timeout_seconds
            or self.default_timeout
        )

        # Construct message payload
        messages = []
        if request.system_prompt:
            messages.append({"role": "system", "content": request.system_prompt})
        for msg in request.messages:
            messages.append({"role": msg.role, "content": msg.content})
        if request.prompt and not any(
            m["role"] == "user" and m["content"] == request.prompt for m in messages
        ):
            messages.append({"role": "user", "content": request.prompt})

        keep_alive = request.metadata.get("keep_alive", "5m")

        payload: dict[str, Any] = {
            "model": model_metadata.model_id,
            "messages": messages,
            "stream": False,
            "keep_alive": keep_alive,
            "options": {
                "temperature": request.temperature,
            },
        }

        if request.max_tokens:
            payload["options"]["num_predict"] = request.max_tokens
        if request.stop_sequences:
            payload["options"]["stop"] = request.stop_sequences

        # Structured output format
        if request.response_schema is not None:
            # If schema model provided, pass schema in format or use "json" mode
            try:
                schema_json = request.response_schema.model_json_schema()
                payload["format"] = schema_json
            except Exception:
                payload["format"] = "json"

        body_bytes = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=body_bytes,
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        start_time = time.perf_counter()
        try:
            with self._opener.open(req, timeout=timeout) as resp:
                latency_ms = (time.perf_counter() - start_time) * 1000.0
                resp_bytes = _read_bounded(resp)
                data = json.loads(resp_bytes.decode("utf-8"))

                msg = data.get("message", {})
                content = msg.get("content", "")

                prompt_tokens = data.get("prompt_eval_count", 0)
                completion_tokens = data.get("eval_count", 0)
                total_tokens = prompt_tokens + completion_tokens

                return ModelResponse(
                    request_id=request.request_id,
                    model_id=model_metadata.model_id,
                    provider=self.provider_name,
                    content=content,
                    usage=TokenUsage(
                        prompt_tokens=prompt_tokens,
                        completion_tokens=completion_tokens,
                        total_tokens=total_tokens,
                    ),
                    latency_ms=latency_ms,
                    finish_reason=data.get("done_reason", "stop"),
                    raw_metadata={
                        "total_duration": data.get("total_duration"),
                        "load_duration": data.get("load_duration"),
                    },
                )
        except urllib.error.HTTPError as e:
            latency_ms = (time.perf_counter() - start_time) * 1000.0
            error_body = e.read().decode("utf-8", errors="replace")
            if e.code == 404:
                raise ModelNotFoundError(
                    f"Model '{model_metadata.model_id}' not found on Ollama: {error_body}"
                ) from e
            raise ProviderUnavailableError(f"Ollama returned HTTP {e.code}: {error_body}") from e
        except TimeoutError as e:
            raise ModelTimeoutError(
                f"Ollama request timed out after {timeout:.1f}s (model: {model_metadata.model_id})"
            ) from e
        except urllib.error.URLError as e:
            if isinstance(e.reason, (socket.timeout, TimeoutError)):
                raise ModelTimeoutError(
                    f"Ollama request timed out after {timeout:.1f}s: {e.reason}"
                ) from e
            raise ProviderConnectionError(
                f"Cannot connect to Ollama at {self.base_url}: {e.reason}"
            ) from e
        except Exception as e:
            raise ProviderUnavailableError(
                f"Unexpected error communicating with Ollama: {e}"
            ) from e
