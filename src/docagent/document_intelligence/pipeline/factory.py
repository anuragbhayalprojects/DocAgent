"""Convenience module alias for pipeline_factory."""

from docagent.document_intelligence.pipeline.pipeline_factory import (
    PipelineFactory,
    get_default_pipelines_dir,
)

__all__ = ["PipelineFactory", "get_default_pipelines_dir"]
