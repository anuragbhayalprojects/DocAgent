"""Pipeline Execution Context and State Container (Phase 2E).

Provides thread-safe state storage across pipeline stages, intermediate artifact
tracking, workspace path confinement validation, and cooperative cancellation.
"""

from __future__ import annotations

import threading
import uuid
from pathlib import Path
from typing import Any

from docagent.agent_governance.autonomy import validate_workspace_path
from docagent.document_intelligence.pipeline.models import PipelineArtifact


class PipelineContext:
    """Execution context and state bus shared across pipeline stages."""

    def __init__(
        self,
        execution_id: str | None = None,
        task_id: str | None = None,
        initial_inputs: dict[str, Any] | None = None,
        workspace_path: Path | str | None = None,
    ) -> None:
        self.execution_id = execution_id or f"pipe_exec_{uuid.uuid4().hex[:12]}"
        self.task_id = task_id
        self._lock = threading.RLock()
        self._state: dict[str, Any] = dict(initial_inputs or {})
        self._artifacts: dict[str, PipelineArtifact] = {}
        self._cancelled: bool = False
        self._workspace_path = Path(workspace_path) if workspace_path else Path.cwd()

        # Workspace containment check on source path if present
        source_path = self._state.get("source_path")
        if source_path:
            self._validate_path(str(source_path))

    def _validate_path(self, path_str: str) -> None:
        """Enforce workspace containment on input paths."""
        p = Path(path_str)
        if not p.is_absolute():
            p = (self._workspace_path / p).resolve()
        if not validate_workspace_path(str(p), is_output=False):
            raise PermissionError(f"Path '{path_str}' violates workspace boundary constraints")

    def get(self, key: str, default: Any = None) -> Any:
        """Retrieve a value from context."""
        with self._lock:
            return self._state.get(key, default)

    def set(self, key: str, value: Any) -> None:
        """Store a value in context."""
        with self._lock:
            self._state[key] = value

    def has(self, key: str) -> bool:
        """Check whether a key exists in context."""
        with self._lock:
            return key in self._state

    def update(self, values: dict[str, Any]) -> None:
        """Batch update context state."""
        with self._lock:
            self._state.update(values)

    def add_artifact(self, artifact_name: str, artifact: PipelineArtifact) -> None:
        """Register a generated artifact in context."""
        with self._lock:
            self._artifacts[artifact_name] = artifact

    def get_artifacts(self) -> dict[str, PipelineArtifact]:
        """Return a copy of all registered artifacts."""
        with self._lock:
            return dict(self._artifacts)

    def get_artifact(self, artifact_name: str) -> PipelineArtifact | None:
        """Retrieve a specific artifact by name."""
        with self._lock:
            return self._artifacts.get(artifact_name)

    def request_cancellation(self) -> None:
        """Signal cooperative cancellation to running pipeline stages."""
        with self._lock:
            self._cancelled = True

    def is_cancelled(self) -> bool:
        """Check if cancellation has been requested."""
        with self._lock:
            return self._cancelled

    def get_snapshot(self) -> dict[str, Any]:
        """Return a shallow copy of current state for condition evaluation."""
        with self._lock:
            return dict(self._state)

    def get_safe_summary(self) -> dict[str, Any]:
        """Return safe telemetry summary omitting large raw document contents."""
        with self._lock:
            safe: dict[str, Any] = {}
            for k, v in self._state.items():
                if k in ("raw_text", "full_text", "document_bytes", "image_bytes"):
                    safe[k] = f"<{len(str(v))} bytes omitted>"
                elif isinstance(v, (str, int, float, bool, list, dict)) and len(str(v)) < 1000:
                    safe[k] = v
                else:
                    safe[k] = f"<{type(v).__name__}>"
            return safe
