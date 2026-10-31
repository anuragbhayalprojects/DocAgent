"""Model provider adapters."""

from docagent.models.providers.base import BaseProviderAdapter, ProviderHealth
from docagent.models.providers.mlx import MLXProviderAdapter
from docagent.models.providers.mock import MockProviderAdapter
from docagent.models.providers.ollama import OllamaProviderAdapter

__all__ = [
    "BaseProviderAdapter",
    "MLXProviderAdapter",
    "MockProviderAdapter",
    "OllamaProviderAdapter",
    "ProviderHealth",
]
