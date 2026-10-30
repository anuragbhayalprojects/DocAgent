"""DocAgent Model Gateway & Providers.

Responsibilities:
- Provider-independent model gateway
- Capability registry and routing
- Provider adapters (Ollama, MLX, etc.)
- Enforces model-independence so Agent Core requests capabilities rather than specific models
"""
