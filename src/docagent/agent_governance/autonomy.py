"""Autonomy Levels and Workspace Boundary Controls for DocAgent.

Defines the three-tier autonomy model and deterministic workspace containment validation.
"""

from collections.abc import Sequence
from enum import IntEnum
from pathlib import Path


class AutonomyLevel(IntEnum):
    """Tiered autonomy model for DocAgent operations."""

    LEVEL_1 = 1  # Autonomous analysis: read, parse, extract, calculate, compare, report
    LEVEL_2 = 2  # Controlled workspace operations: scoped modifications to authorized directories
    LEVEL_3 = 3  # Consequential or external operations: requires explicit human approval


DEFAULT_ALLOWED_WORKSPACE_ROOTS = [
    "data/artifacts",
    "data/temporary",
    "data/cache",
]


def validate_workspace_path(
    path: str | Path,
    allowed_roots: Sequence[str | Path] | None = None,
) -> bool:
    """Validate that a target path is strictly contained within designated workspace boundaries.

    Rejects directory traversal (e.g. '..'), home expansion ('~'), and paths outside
    the authorized workspace roots.
    """
    raw_str = str(path).strip()
    if not raw_str:
        return False

    # Block path traversal sequences
    if ".." in Path(raw_str).parts:
        return False

    if raw_str.startswith("~"):
        return False

    roots = allowed_roots or DEFAULT_ALLOWED_WORKSPACE_ROOTS
    norm_target = Path(raw_str).as_posix()

    # Reject absolute root access (e.g. /etc, /var) unless matching an allowed root
    for root in roots:
        norm_root = Path(root).as_posix().rstrip("/")
        if norm_target == norm_root or norm_target.startswith(norm_root + "/"):
            return True

    return False
