"""Comprehensive Unit Tests for Subprocess Isolation Runner (ADR-0017).

Tests:
1. Successful execution and stdout capture.
2. Non-zero exit code and stderr capture.
3. Timeout and hard SIGKILL termination of infinite uncooperative child process.
4. Cancellation token triggering graceful/hard process termination.
5. Large output truncation exceeding max_output_bytes.
6. Temporary directory creation and guaranteed cleanup.
7. Workspace boundary input/output validation.
8. Integration with ToolExecutionEngine.
"""

import json
import sys
import time
from pathlib import Path
from typing import Any

import pytest

from docagent.tools.base import BaseTool
from docagent.tools.executor import ToolExecutionEngine
from docagent.tools.isolation.cancellation import CancellationToken
from docagent.tools.isolation.models import (
    SubprocessExecutionRequest,
)
from docagent.tools.isolation.runner import SubprocessRunner
from docagent.tools.models import (
    ToolCategory,
    ToolExecutionMode,
    ToolMetadata,
)
from docagent.tools.registry import ToolRegistry


def test_subprocess_runner_success(tmp_path: Path) -> None:
    """Verify clean successful subprocess execution and stdout capture."""
    runner = SubprocessRunner(base_temp_dir=tmp_path / "temp")
    req = SubprocessExecutionRequest(
        command=[sys.executable, "-c", "print('hello from isolated subprocess')"],
        timeout_seconds=5.0,
    )
    result = runner.run(req)

    assert result.exit_code == 0
    assert "hello from isolated subprocess" in result.stdout
    assert result.timed_out is False
    assert result.cancelled is False
    assert result.duration_ms > 0.0


def test_subprocess_runner_nonzero_exit(tmp_path: Path) -> None:
    """Verify non-zero exit code and stderr capture."""
    runner = SubprocessRunner(base_temp_dir=tmp_path / "temp")
    req = SubprocessExecutionRequest(
        command=[
            sys.executable,
            "-c",
            "import sys; sys.stderr.write('fatal parsing error\\n'); sys.exit(42)",
        ],
        timeout_seconds=5.0,
    )
    result = runner.run(req)

    assert result.exit_code == 42
    assert "fatal parsing error" in result.stderr
    assert result.timed_out is False


def test_subprocess_runner_timeout_hard_kill(tmp_path: Path) -> None:
    """Verify uncooperative infinite loop is terminated by timeout using hard SIGKILL."""
    runner = SubprocessRunner(base_temp_dir=tmp_path / "temp")
    # Child ignores SIGTERM using signal.signal(signal.SIGTERM, signal.SIG_IGN)
    # This proves the runner escalates to SIGKILL to prevent hung processes
    command = [
        sys.executable,
        "-c",
        "import time, signal\n"
        "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
        "while True:\n"
        "    time.sleep(0.1)\n",
    ]
    req = SubprocessExecutionRequest(
        command=command,
        timeout_seconds=0.5,
    )

    start = time.perf_counter()
    result = runner.run(req)
    duration = time.perf_counter() - start

    assert result.timed_out is True
    # Should be killed in approximately timeout + grace period (~1.5s max)
    assert duration < 3.0
    assert result.exit_code is not None or result.termination_signal is not None


def test_subprocess_runner_cancellation(tmp_path: Path) -> None:
    """Verify external CancellationToken aborts running subprocess."""
    runner = SubprocessRunner(base_temp_dir=tmp_path / "temp")
    token = CancellationToken()

    import threading

    def trigger_cancel() -> None:
        time.sleep(0.2)
        token.cancel("User requested immediate abort")

    threading.Thread(target=trigger_cancel).start()

    command = [sys.executable, "-c", "import time; time.sleep(5.0)"]
    req = SubprocessExecutionRequest(
        command=command,
        timeout_seconds=5.0,
    )

    result = runner.run(req, cancellation_token=token)

    assert result.cancelled is True
    assert result.timed_out is False


def test_subprocess_runner_large_output_truncation(tmp_path: Path) -> None:
    """Verify output exceeding max_output_bytes is safely truncated to avoid buffer memory DoS."""
    runner = SubprocessRunner(base_temp_dir=tmp_path / "temp")
    # Generates 100,000 bytes
    command = [sys.executable, "-c", "print('A' * 100000)"]
    req = SubprocessExecutionRequest(
        command=command,
        max_output_bytes=1024,  # Truncate at 1KB
        timeout_seconds=5.0,
    )

    result = runner.run(req)

    assert result.exit_code == 0
    assert result.truncated is True
    assert len(result.stdout) <= 1024


def test_subprocess_runner_tempdir_cleanup(tmp_path: Path) -> None:
    """Verify isolated temporary directory is created and cleaned up unconditionally."""
    base_temp = tmp_path / "base_temp"
    runner = SubprocessRunner(base_temp_dir=base_temp)

    req = SubprocessExecutionRequest(
        command=[
            sys.executable,
            "-c",
            "import os, pathlib; "
            "pathlib.Path(os.environ['TMPDIR'], 'temp_file.txt').write_text('tmp')",
        ],
        isolate_tmpdir=True,
        timeout_seconds=5.0,
    )

    result = runner.run(req)

    assert result.exit_code == 0
    assert result.isolated_tmpdir is not None
    # Verify the temporary directory was deleted in finally block
    assert not Path(result.isolated_tmpdir).exists()


class DummyIsolatedDocumentTool(BaseTool):
    def __init__(self) -> None:
        super().__init__(
            metadata=ToolMetadata(
                tool_id="dummy_doc_tool",
                name="Dummy Document Tool",
                category=ToolCategory.DOCUMENT_TOOLS,
                execution_mode=ToolExecutionMode.SUBPROCESS_ISOLATED,
                timeout_seconds=5.0,
                description="Simulated document parser running in subprocess",
            )
        )

    def execute(self, parameters: dict[str, Any], deadline: float | None = None) -> dict[str, Any]:
        doc_name = parameters.get("filename", "unknown")
        if parameters.get("hang"):
            import time

            time.sleep(10.0)
        return {"parsed_document": doc_name, "pages": 12}


def test_tool_execution_engine_with_subprocess_runner(tmp_path: Path) -> None:
    """Verify ToolExecutionEngine dispatches SUBPROCESS_ISOLATED tools via SubprocessRunner."""
    registry = ToolRegistry()
    tool = DummyIsolatedDocumentTool()
    registry.register(tool)

    runner = SubprocessRunner(base_temp_dir=tmp_path / "temp")
    engine = ToolExecutionEngine(registry=registry, subprocess_runner=runner)

    # 1. Successful execution
    res = engine.execute_tool("dummy_doc_tool", {"filename": "report.pdf"})
    assert res.success is True
    assert res.output == {"parsed_document": "report.pdf", "pages": 12}

    # 2. Timeout execution
    hang_res = engine.execute_tool("dummy_doc_tool", {"filename": "hang.pdf", "hang": True})
    assert hang_res.success is False
    assert "STEP_TIMEOUT" in (hang_res.error or "")


def test_worker_main_branches(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Directly test worker.py entrypoint execution paths and error codes."""
    import json

    from docagent.tools.isolation.worker import main

    # 1. Missing input file -> exit code 1
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "worker",
            "--tool",
            "dummy_doc_tool",
            "--input",
            str(tmp_path / "missing.json"),
            "--output",
            str(tmp_path / "out.json"),
        ],
    )
    assert main() == 1

    # 2. Invalid input JSON -> exit code 1
    bad_json = tmp_path / "bad.json"
    bad_json.write_text("not-a-json-object")
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "worker",
            "--tool",
            "dummy_doc_tool",
            "--input",
            str(bad_json),
            "--output",
            str(tmp_path / "out.json"),
        ],
    )
    assert main() == 1

    # 3. Failed module import -> exit code 2
    valid_json = tmp_path / "params.json"
    valid_json.write_text(json.dumps({"filename": "test.pdf"}))
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "worker",
            "--tool",
            "dummy",
            "--input",
            str(valid_json),
            "--output",
            str(tmp_path / "out.json"),
            "--module",
            "non_existent_module_xyz",
            "--class-name",
            "BadClass",
        ],
    )
    assert main() == 2

    # 4. Tool not found in registry -> exit code 2
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "worker",
            "--tool",
            "unknown_tool_id_123",
            "--input",
            str(valid_json),
            "--output",
            str(tmp_path / "out.json"),
        ],
    )
    assert main() == 2

    # 5. Successful execution with module and class name -> exit code 0
    out_file = tmp_path / "out_success.json"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "worker",
            "--tool",
            "dummy_doc_tool",
            "--input",
            str(valid_json),
            "--output",
            str(out_file),
            "--module",
            "tests.unit.test_subprocess_runner",
            "--class-name",
            "DummyIsolatedDocumentTool",
        ],
    )
    assert main() == 0
    assert out_file.exists()
    out_data = json.loads(out_file.read_text())
    assert out_data == {"parsed_document": "test.pdf", "pages": 12}


def test_subprocess_runner_path_validation_and_cancellation_properties(tmp_path: Path) -> None:
    """Verify input/output path checks and CancellationToken property coverage."""
    from pydantic import ValidationError

    runner = SubprocessRunner(base_temp_dir=tmp_path / "temp")

    # Command must be list with at least one item
    with pytest.raises(ValidationError):
        SubprocessExecutionRequest(command=[])

    # Path outside workspace
    outside_path = Path("/etc/passwd")
    with pytest.raises(PermissionError, match="violates workspace boundaries"):
        runner.run(
            SubprocessExecutionRequest(
                command=[sys.executable, "-c", "print(1)"],
                allowed_input_paths=[outside_path],
            )
        )

    with pytest.raises(PermissionError, match="violates workspace boundaries"):
        runner.run(
            SubprocessExecutionRequest(
                command=[sys.executable, "-c", "print(1)"],
                allowed_output_paths=[outside_path],
            )
        )

    # CancellationToken properties
    token = CancellationToken()
    assert token.is_cancelled is False
    assert token.reason is None
    token.cancel("Explicit stop")
    assert token.is_cancelled is True
    assert token.reason == "Explicit stop"


def test_subprocess_runner_simultaneous_flooding_bounded(tmp_path: Path) -> None:
    """Verify simultaneous high-volume output flood is bounded during consumption (2A-L01)."""
    runner = SubprocessRunner(base_temp_dir=tmp_path / "temp")

    # Child writes 500KB to stdout and 500KB to stderr
    code = (
        "import sys; "
        "sys.stdout.write('A' * 500000); sys.stdout.flush(); "
        "sys.stderr.write('B' * 500000); sys.stderr.flush()"
    )
    req = SubprocessExecutionRequest(
        command=[sys.executable, "-c", code],
        max_output_bytes=2048,  # Restrict buffer to 2KB
        timeout_seconds=5.0,
    )

    res = runner.run(req)

    assert res.exit_code == 0
    assert res.truncated is True
    assert len(res.stdout.encode("utf-8")) == 2048
    assert len(res.stderr.encode("utf-8")) == 2048


def test_subprocess_runner_flood_followed_by_timeout(tmp_path: Path) -> None:
    """Verify child flooding output and then sleeping triggers hard timeout without deadlock."""
    runner = SubprocessRunner(base_temp_dir=tmp_path / "temp")

    code = "import sys, time; sys.stdout.write('X' * 200000); sys.stdout.flush(); time.sleep(10)"
    req = SubprocessExecutionRequest(
        command=[sys.executable, "-c", code],
        max_output_bytes=1024,
        timeout_seconds=0.6,
    )

    res = runner.run(req)

    assert res.timed_out is True
    assert res.truncated is True
    assert len(res.stdout.encode("utf-8")) <= 1024


def test_subprocess_runner_flood_followed_by_cancellation(tmp_path: Path) -> None:
    """Verify child flooding output is preempted cleanly on external cancellation."""
    runner = SubprocessRunner(base_temp_dir=tmp_path / "temp")
    token = CancellationToken()

    code = "import sys, time; sys.stdout.write('Y' * 200000); sys.stdout.flush(); time.sleep(10)"
    req = SubprocessExecutionRequest(
        command=[sys.executable, "-c", code],
        max_output_bytes=1024,
        timeout_seconds=10.0,
    )

    # Cancel immediately
    token.cancel("User aborted")
    res = runner.run(req, cancellation_token=token)

    assert res.cancelled is True


def test_worker_main_execution_paths(tmp_path: Path) -> None:
    """Verify worker.main error codes and execution paths."""
    from docagent.tools.isolation import worker

    in_file = tmp_path / "input.json"
    out_file = tmp_path / "output.json"

    # 1. Missing files / bad args
    assert (
        worker.main(
            [
                "--tool",
                "identify_file_format",
                "--input",
                str(tmp_path / "nonexistent.json"),
                "--output",
                str(out_file),
            ]
        )
        == 1
    )

    # 2. Worker security violation (path parameter outside containment)
    in_file.write_text(json.dumps({"file_path": "/etc/shadow"}))
    assert (
        worker.main(
            [
                "--tool",
                "identify_file_format",
                "--module",
                "docagent.document_intelligence.tools.identify_tool",
                "--class-name",
                "IdentifyFileFormatTool",
                "--input",
                str(in_file),
                "--output",
                str(out_file),
            ]
        )
        == 4
    )

    # 3. Worker execution error (tool throws)
    in_file.write_text(json.dumps({}))
    assert (
        worker.main(
            [
                "--tool",
                "identify_file_format",
                "--module",
                "docagent.document_intelligence.tools.identify_tool",
                "--class-name",
                "IdentifyFileFormatTool",
                "--input",
                str(in_file),
                "--output",
                str(out_file),
            ]
        )
        == 3
    )
