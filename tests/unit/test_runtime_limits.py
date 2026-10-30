"""Unit tests for RuntimeLimits configuration loading and validation."""

import tempfile
from pathlib import Path

import pytest
from pydantic import ValidationError

from docagent.agent_core.runtime.runtime import RuntimeLimits

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_YAML_PATH = PROJECT_ROOT / "config" / "runtime" / "runtime_limits.yaml"


def test_runtime_limits_from_default_yaml() -> None:
    """Verify loading from standard config/runtime/runtime_limits.yaml matches defined values."""
    limits = RuntimeLimits.from_yaml(DEFAULT_YAML_PATH)

    assert limits.max_execution_steps == 25
    assert limits.task_timeout_seconds == 300.0
    assert limits.step_timeout_seconds == 60.0
    assert limits.consecutive_failures_before_pause == 3
    assert limits.max_retries_per_step == 2


def test_runtime_limits_from_custom_yaml() -> None:
    """Verify loading custom valid configuration overrides defaults."""
    custom_yaml = """
loop_limits:
  max_iterations_per_task: 10
  task_timeout_seconds: 120
  step_timeout_seconds: 30

tool_limits:
  consecutive_tool_failures_before_pause: 2

retry_policy:
  max_retries: 1
"""
    with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False) as tmp:
        tmp.write(custom_yaml)
        tmp_path = Path(tmp.name)

    try:
        limits = RuntimeLimits.from_yaml(tmp_path)
        assert limits.max_execution_steps == 10
        assert limits.task_timeout_seconds == 120.0
        assert limits.step_timeout_seconds == 30.0
        assert limits.consecutive_failures_before_pause == 2
        assert limits.max_retries_per_step == 1
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def test_runtime_limits_rejects_malformed_yaml() -> None:
    """Verify loading malformed YAML (e.g., negative limits) raises validation error."""
    malformed_yaml = """
loop_limits:
  max_iterations_per_task: -5
"""
    with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False) as tmp:
        tmp.write(malformed_yaml)
        tmp_path = Path(tmp.name)

    try:
        with pytest.raises((ValueError, ValidationError)):
            RuntimeLimits.from_yaml(tmp_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def test_runtime_limits_missing_file() -> None:
    """Verify loading nonexistent file raises FileNotFoundError."""
    with pytest.raises(FileNotFoundError):
        RuntimeLimits.from_yaml(Path("/nonexistent/limits.yaml"))
