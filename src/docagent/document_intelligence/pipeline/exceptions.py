"""Domain Exceptions for Document Intelligence Pipeline Operations (Phase 2E)."""

from __future__ import annotations

from typing import Any


class PipelineError(Exception):
    """Base exception for all pipeline-related failures."""

    def __init__(
        self,
        message: str,
        code: str = "PIPELINE_ERROR",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.details = details or {}


class PipelineValidationError(PipelineError):
    """Raised when a pipeline definition or stage configuration is invalid."""

    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="PIPELINE_VALIDATION_ERROR", details=details)


class DependencyResolutionError(PipelineError):
    """Raised when stage dependencies cannot be resolved or form a cycle."""

    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="DEPENDENCY_RESOLUTION_ERROR", details=details)


class MissingInputError(PipelineError):
    """Raised when a required input key is absent from the execution context."""

    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="MISSING_INPUT_ERROR", details=details)


class StageExecutionError(PipelineError):
    """Raised when an unrecoverable failure occurs during stage execution."""

    def __init__(
        self,
        message: str,
        stage_id: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        d = details or {}
        d["stage_id"] = stage_id
        super().__init__(message, code="STAGE_EXECUTION_ERROR", details=d)
        self.stage_id = stage_id


class StageTimeoutError(StageExecutionError):
    """Raised when a stage exceeds its timeout deadline."""

    def __init__(self, message: str, stage_id: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, stage_id=stage_id, details=details)
        self.code = "STAGE_TIMEOUT_ERROR"


class PipelineTimeoutError(PipelineError):
    """Raised when an entire pipeline exceeds its execution timeout."""

    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="PIPELINE_TIMEOUT_ERROR", details=details)


class PipelineCancelledError(PipelineError):
    """Raised when pipeline execution is cancelled by the agent core or user."""

    def __init__(
        self,
        message: str = "Pipeline execution was cancelled",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message, code="PIPELINE_CANCELLED", details=details)
