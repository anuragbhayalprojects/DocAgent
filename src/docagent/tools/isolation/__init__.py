"""Subprocess Isolation Framework for DocAgent (ADR-0017).

Provides process-tree isolation, hard timeout enforcement via SIGTERM/SIGKILL,
output size bounds, and temporary workspace containment.
"""

from docagent.tools.isolation.cancellation import CancellationToken
from docagent.tools.isolation.models import (
    SubprocessExecutionRequest,
    SubprocessExecutionResult,
)
from docagent.tools.isolation.runner import SubprocessRunner

__all__ = [
    "CancellationToken",
    "SubprocessExecutionRequest",
    "SubprocessExecutionResult",
    "SubprocessRunner",
]
