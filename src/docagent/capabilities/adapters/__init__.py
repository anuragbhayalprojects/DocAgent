"""Capability Adapters for DocAgent Subsystems."""

from docagent.capabilities.adapters.base import BaseCapabilityAdapter
from docagent.capabilities.adapters.model_adapter import ModelCapabilityAdapter
from docagent.capabilities.adapters.pipeline_adapter import PipelineCapabilityAdapter
from docagent.capabilities.adapters.recipe_adapter import RecipeCapabilityAdapter
from docagent.capabilities.adapters.tool_adapter import ToolCapabilityAdapter

__all__ = [
    "BaseCapabilityAdapter",
    "ModelCapabilityAdapter",
    "PipelineCapabilityAdapter",
    "RecipeCapabilityAdapter",
    "ToolCapabilityAdapter",
]
