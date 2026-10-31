"""DocAgent MLX Provider Adapter for Apple Silicon.

Provides native Metal-accelerated local inference on Apple Silicon hardware.
Gracefully detects whether mlx-lm is installed and available, avoiding hard dependency requirements.
"""

from __future__ import annotations

import logging
import platform
import time
from collections.abc import Callable

from docagent.models.gateway.exceptions import (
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


class MLXProviderAdapter(BaseProviderAdapter):
    """Adapter for Apple Silicon Metal acceleration via MLX."""

    def __init__(
        self,
        generate_fn: Callable[[ModelRequest, ModelMetadata], ModelResponse] | None = None,
    ) -> None:
        super().__init__(provider_name="mlx")
        self._generate_fn = generate_fn
        self._has_mlx = self._check_mlx_available()

    @staticmethod
    def _check_mlx_available() -> bool:
        """Check if running on Darwin ARM64 and mlx/mlx_lm packages are importable."""
        if platform.system() != "Darwin" or platform.machine() != "arm64":
            return False
        try:
            import importlib

            importlib.import_module("mlx_lm")
            return True
        except ImportError:
            return False

    def check_health(self) -> ProviderHealth:
        """Verify Apple Silicon hardware support and MLX package availability."""
        is_arm_mac = platform.system() == "Darwin" and platform.machine() == "arm64"
        start_time = time.perf_counter()

        if self._generate_fn is not None:
            # Custom test mock injection
            return ProviderHealth(
                provider_name=self.provider_name,
                is_healthy=True,
                latency_ms=(time.perf_counter() - start_time) * 1000.0,
                details={"mode": "injected_runtime", "apple_silicon": is_arm_mac},
            )

        if not is_arm_mac:
            return ProviderHealth(
                provider_name=self.provider_name,
                is_healthy=False,
                latency_ms=(time.perf_counter() - start_time) * 1000.0,
                details={"error": "MLX requires Apple Silicon hardware (Darwin arm64)"},
            )

        if not self._has_mlx:
            return ProviderHealth(
                provider_name=self.provider_name,
                is_healthy=False,
                latency_ms=(time.perf_counter() - start_time) * 1000.0,
                details={
                    "error": (
                        "mlx-lm is not installed in the environment. "
                        "Install via 'pip install mlx-lm' when native Metal inference is needed."
                    ),
                    "apple_silicon": True,
                },
            )

        return ProviderHealth(
            provider_name=self.provider_name,
            is_healthy=True,
            latency_ms=(time.perf_counter() - start_time) * 1000.0,
            details={"apple_silicon": True, "metal_accelerated": True},
        )

    def is_available(self) -> bool:
        """Return True if MLX runtime is healthy and ready for local inference."""
        return self.check_health().is_healthy

    def generate(self, request: ModelRequest, model_metadata: ModelMetadata) -> ModelResponse:
        """Generate response via MLX runtime."""
        if self._generate_fn is not None:
            return self._generate_fn(request, model_metadata)

        if not self.is_available():
            err_msg = self.check_health().details.get("error", "unknown")
            raise ProviderUnavailableError(f"MLX provider is unavailable on this host: {err_msg}")

        # Real MLX invocation if mlx_lm is installed
        try:
            import importlib

            mlx_lm = importlib.import_module("mlx_lm")

            start_time = time.perf_counter()
            prompt = request.prompt
            if request.system_prompt:
                prompt = f"{request.system_prompt}\n\n{prompt}"

            # In Phase 1C, models must be pre-downloaded; no automatic download
            model, tokenizer = mlx_lm.load(model_metadata.model_id)
            output = mlx_lm.generate(
                model,
                tokenizer,
                prompt=prompt,
                temp=request.temperature,
                max_tokens=request.max_tokens or 1024,
            )
            latency_ms = (time.perf_counter() - start_time) * 1000.0
            return ModelResponse(
                request_id=request.request_id,
                model_id=model_metadata.model_id,
                provider=self.provider_name,
                content=output,
                usage=TokenUsage(
                    prompt_tokens=len(prompt.split()),
                    completion_tokens=len(output.split()),
                    total_tokens=len(prompt.split()) + len(output.split()),
                ),
                latency_ms=latency_ms,
            )
        except Exception as e:
            raise ProviderUnavailableError(f"MLX generation failed: {e}") from e
