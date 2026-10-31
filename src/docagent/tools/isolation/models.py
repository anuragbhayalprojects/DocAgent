"""Domain models for isolated subprocess execution (ADR-0017)."""

from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field


class SubprocessExecutionRequest(BaseModel):
    """Specification of an isolated subprocess execution task."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    command: list[str] = Field(..., min_length=1, description="Command executable and arguments")
    timeout_seconds: float = Field(default=30.0, gt=0.0, description="Hard timeout in seconds")
    max_output_bytes: int = Field(
        default=5 * 1024 * 1024, gt=0, description="Maximum captured stdout/stderr size in bytes"
    )
    env_vars: dict[str, str] = Field(
        default_factory=dict, description="Custom environment variable overrides"
    )
    working_dir: Path | None = Field(default=None, description="Optional working directory")
    isolate_tmpdir: bool = Field(
        default=True, description="Create and mount an isolated per-invocation temporary directory"
    )
    allowed_input_paths: list[Path] = Field(
        default_factory=list, description="Validated input paths for containment check"
    )
    allowed_output_paths: list[Path] = Field(
        default_factory=list, description="Validated output paths for containment check"
    )


class SubprocessExecutionResult(BaseModel):
    """Result of an isolated subprocess execution."""

    exit_code: int | None = Field(default=None, description="Process exit code, or None if killed")
    stdout: str = Field(default="", description="Captured standard output")
    stderr: str = Field(default="", description="Captured standard error")
    timed_out: bool = Field(default=False, description="Whether process exceeded timeout deadline")
    cancelled: bool = Field(default=False, description="Whether process was cancelled externally")
    duration_ms: float = Field(default=0.0, description="Total execution duration in milliseconds")
    isolated_tmpdir: str | None = Field(
        default=None, description="Path to isolated tmpdir (if created)"
    )
    termination_signal: int | None = Field(
        default=None, description="OS signal used to kill process (e.g. SIGKILL, SIGTERM)"
    )
    truncated: bool = Field(default=False, description="Whether stdout/stderr was truncated")
