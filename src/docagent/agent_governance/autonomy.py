"""Autonomy Levels and Workspace Boundary Controls for DocAgent.

Defines the three-tier autonomy model and deterministic workspace containment validation.
"""

import os
import tempfile
from collections.abc import Sequence
from enum import IntEnum
from pathlib import Path


class AutonomyLevel(IntEnum):
    """Tiered autonomy model for DocAgent operations."""

    LEVEL_1 = 1  # Autonomous analysis: read, parse, extract, calculate, compare, report
    LEVEL_2 = 2  # Controlled workspace operations: scoped modifications to authorized directories
    LEVEL_3 = 3  # Consequential or external operations: requires explicit human approval


DEFAULT_ALLOWED_INPUT_ROOTS: list[str] = [
    "data/raw",
    "data/sample_documents",
    "data/processed",
    "data/artifacts",
    "data/temporary",
    "data/cache",
]

DEFAULT_ALLOWED_OUTPUT_ROOTS: list[str] = [
    "data/processed",
    "data/artifacts",
    "data/temporary",
    "data/cache",
]

DEFAULT_ALLOWED_WORKSPACE_ROOTS: list[str] = [
    "data/artifacts",
    "data/temporary",
    "data/cache",
]


def validate_workspace_path(
    path: str | Path,
    allowed_roots: Sequence[str | Path] | None = None,
    is_output: bool = False,
) -> bool:
    """Validate that a target path is strictly contained within designated workspace boundaries.

    Rejects directory traversal (e.g. '..'), home expansion ('~'), symlink escapes,
    and paths outside the authorized workspace roots. Distinguishes input vs output paths.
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

    try:
        resolved_target = target_path.resolve()
    except (OSError, RuntimeError):
        return False

    # 1. If explicit allowed_roots are provided, enforce strictly against them
    if allowed_roots is not None:
        for root in allowed_roots:
            try:
                resolved_root = Path(root).resolve()
                if resolved_target == resolved_root or resolved_target.is_relative_to(
                    resolved_root
                ):
                    return True
            except (OSError, RuntimeError, ValueError):
                continue
        return False

    # 2. Check roots conveyed from parent runner via environment (2A-M01)
    env_key = "DOCAGENT_ALLOWED_OUTPUT_ROOTS" if is_output else "DOCAGENT_ALLOWED_INPUT_ROOTS"
    env_roots = os.environ.get(env_key)
    if env_roots:
        for r_str in env_roots.split(os.pathsep):
            if not r_str:
                continue
            try:
                r_path = Path(r_str).resolve()
                if resolved_target == r_path or resolved_target.is_relative_to(r_path):
                    return True
            except (OSError, RuntimeError, ValueError):
                continue

    # 3. Check default approved roots
    default_roots = DEFAULT_ALLOWED_OUTPUT_ROOTS if is_output else DEFAULT_ALLOWED_INPUT_ROOTS
    for root in default_roots:
        try:
            resolved_root = Path(root).resolve()
            if resolved_target == resolved_root or resolved_target.is_relative_to(resolved_root):
                return True
        except (OSError, RuntimeError, ValueError):
            continue

    # 4. Allow system temp directory for ephemeral staging and test execution when using defaults
    try:
        sys_temp = Path(tempfile.gettempdir()).resolve()
        if resolved_target == sys_temp or resolved_target.is_relative_to(sys_temp):
            return True
    except (OSError, RuntimeError, ValueError):
        pass

    return False
