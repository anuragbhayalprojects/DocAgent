"""Thread-safe cancellation token for asynchronous and subprocess execution."""

from threading import Lock


class CancellationToken:
    """Thread-safe cancellation token allowing external cancellation triggers."""

    def __init__(self) -> None:
        self._is_cancelled = False
        self._reason: str | None = None
        self._lock = Lock()

    def cancel(self, reason: str = "Execution cancelled by caller") -> None:
        """Trigger cancellation."""
        with self._lock:
            self._is_cancelled = True
            self._reason = reason

    @property
    def is_cancelled(self) -> bool:
        """Return True if cancellation has been requested."""
        with self._lock:
            return self._is_cancelled

    @property
    def reason(self) -> str | None:
        """Return cancellation reason if cancelled."""
        with self._lock:
            return self._reason
