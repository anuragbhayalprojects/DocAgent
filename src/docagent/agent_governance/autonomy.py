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

    Rejects directory traversal (e.g. '..'), home expansion ('~'), symlink escapes,
    and paths outside the authorized workspace roots.
    """
    raw_str = str(path).strip()
    if not raw_str:
        return False

    target_path = Path(raw_str)

    # Block explicit path traversal sequences and home expansion
    if ".." in target_path.parts:
        return False

    if raw_str.startswith("~"):
        return False

    roots = allowed_roots or DEFAULT_ALLOWED_WORKSPACE_ROOTS

    try:
        # Resolve target canonical path (resolves symlinks even if target leaf does not exist yet)
        resolved_target = target_path.resolve()
    except (OSError, RuntimeError):
        return False

    # Check whether the canonical target is contained within any canonical allowed root
    for root in roots:
        try:
            resolved_root = Path(root).resolve()
            if resolved_target == resolved_root or resolved_target.is_relative_to(resolved_root):
                return True
        except (OSError, RuntimeError, ValueError):
            continue

    return False
