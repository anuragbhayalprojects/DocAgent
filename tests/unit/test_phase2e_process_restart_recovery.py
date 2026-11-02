"""Cross-Process Restart Recovery and Checkpoint Resilience Tests.

Verifies Condition C:
1. Child process executes stages 1 & 2, writes checkpoints to SQLite, and exits.
2. Fresh parent process connects to SQLite, instantiates pipeline with resume=True.
3. Stages 1 & 2 are skipped, their context outputs are restored, Stage 3 executes and completes.
4. Additional edge cases:
   - Corrupted checkpoint JSON handling
   - Incomplete stage resumption
   - Failed stage re-execution upon recovery
   - Cancelled stage recovery
   - Duplicate export artifact prevention
"""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from docagent.document_intelligence.ingestion.models import DocumentRecord, DocumentStatus
from docagent.document_intelligence.pipeline.models import (
    PipelineDefinition,
    PipelineStageDefinition,
    PipelineStatus,
    StageCategory,
)
from docagent.document_intelligence.pipeline.pipeline import DocumentIntelligencePipeline
from docagent.document_intelligence.pipeline.pipeline_context import PipelineContext
from docagent.document_intelligence.pipeline.stage_executor import StageExecutor
from docagent.persistence.repository import DocumentJobRecord
from docagent.persistence.sqlite_repository import SQLiteTaskRepository
from docagent.tools.base import BaseTool
from docagent.tools.executor import ToolExecutionEngine
from docagent.tools.models import ToolCategory, ToolMetadata
from docagent.tools.registry import ToolRegistry


class SimpleStateTool(BaseTool):
    """Governed tool that returns preset data and tracks invocation count."""

    def __init__(self, tool_id: str, output: dict[str, Any]) -> None:
        super().__init__(
            metadata=ToolMetadata(
                tool_id=tool_id,
                name=tool_id,
                description=f"Tool {tool_id}",
                category=ToolCategory.DOCUMENT_TOOLS,
            )
        )
        self.output = output
        self.invocations = 0

    def execute(self, parameters: dict[str, Any], deadline: float | None = None) -> dict[str, Any]:
        self.invocations += 1
        return dict(self.output)


# =============================================================================
# 1. Genuine Cross-Process Restart Recovery Test
# =============================================================================


def test_cross_process_restart_recovery(tmp_path: Path) -> None:
    """Run Stages 1 & 2 in child process, then resume and finish Stage 3 in parent."""
    db_path = tmp_path / "cross_process_pipeline.db"
    doc_id = "doc_multiprocess_test_001"

    child_script = f"""
import sys, os, json
from datetime import datetime, UTC
from docagent.persistence.sqlite_repository import SQLiteTaskRepository
from docagent.persistence.repository import DocumentJobRecord
from docagent.document_intelligence.ingestion.models import DocumentRecord, DocumentStatus
from docagent.document_intelligence.pipeline.models import (
    PipelineDefinition, PipelineStageDefinition, StageCategory
)
from docagent.document_intelligence.pipeline.stage_executor import StageExecutor
from docagent.document_intelligence.pipeline.pipeline import DocumentIntelligencePipeline
from docagent.document_intelligence.pipeline.pipeline_context import PipelineContext
from docagent.tools.base import BaseTool
from docagent.tools.registry import ToolRegistry
from docagent.tools.executor import ToolExecutionEngine
from docagent.tools.models import ToolMetadata, ToolCategory as TC

class ChildStageTool(BaseTool):
    def __init__(self, tool_id, output):
        super().__init__(metadata=ToolMetadata(
            tool_id=tool_id, name=tool_id, description="child tool", category=TC.DOCUMENT_TOOLS
        ))
        self.output = output
    def execute(self, parameters, deadline=None):
        return self.output

repo = SQLiteTaskRepository(r"{db_path}")

# Pre-register document
doc = DocumentRecord(
    document_id="{doc_id}",
    file_hash="hash_cross_proc_1",
    original_filename="financial_report.pdf",
    file_size_bytes=4096,
    mime_type="application/pdf",
    detected_format="pdf",
    storage_path="data/raw/financial_report.pdf",
    status=DocumentStatus.INGESTED,
    created_at=datetime.now(UTC).isoformat(),
    updated_at=datetime.now(UTC).isoformat(),
)
repo.save_document(doc)

# Register stage 1 and stage 2 tools
reg = ToolRegistry()
p_pages = ["Page 1 text", "Page 2 text"]
tbl_items = [{{"id": "table_1", "rows": 4, "cols": 3}}]
reg.register(ChildStageTool("parse_digital_pdf", {{"pages": p_pages, "char_count": 2500}}))
reg.register(ChildStageTool("extract_table_data", {{"tables": tbl_items, "table_count": 1}}))
engine = ToolExecutionEngine(reg)
executor = StageExecutor(engine)

# Pipeline with only Stage 1 & 2 (simulating process death before stage 3)
p_def = PipelineDefinition(
    pipeline_id="child_pipe",
    version="1.0.0",
    name="Child Pipeline",
    description="Runs first two stages only",
    stages=[
        PipelineStageDefinition(
            stage_id="stage_parse",
            name="Parsing",
            tool_id="parse_digital_pdf",
            stage_category=StageCategory.PARSING,
            output_keys=["parsed_pages", "char_count"]
        ),
        PipelineStageDefinition(
            stage_id="stage_tables",
            name="Table Extraction",
            tool_id="extract_table_data",
            stage_category=StageCategory.LAYOUT,
            dependencies=["stage_parse"],
            output_keys=["tables", "table_count"]
        ),
    ]
)

pipeline = DocumentIntelligencePipeline(p_def, executor, repository=repo)
ctx = PipelineContext(
    execution_id="exec_child_run_1",
    initial_inputs={{"document_id": "{doc_id}", "file_path": "data/raw/financial_report.pdf"}}
)

result = pipeline.execute(ctx, resume=False)
assert result.status.value == "COMPLETED", f"Child execution failed: {{result.errors}}"
print("CHILD_PROCESS_OK")
"""

    # Run child process
    proc = subprocess.run(
        [sys.executable, "-c", child_script],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "CHILD_PROCESS_OK" in proc.stdout

    # Now verify state in fresh parent process
    assert db_path.exists()
    repo = SQLiteTaskRepository(str(db_path))
    jobs = repo.get_document_jobs(doc_id)
    assert len(jobs) == 2
    job_stages = {j.stage for j in jobs}
    assert job_stages == {"stage_parse", "stage_tables"}
    assert all(j.status == "COMPLETED" for j in jobs)

    # In parent process: define full 3-stage pipeline
    tool_parse = SimpleStateTool("parse_digital_pdf", {"parsed_pages": ["parent"], "char_count": 0})
    tool_tables = SimpleStateTool("extract_table_data", {"tables": [], "table_count": 0})
    tool_report = SimpleStateTool(
        "generate_report", {"report": {"summary": "Generated from resumed data"}}
    )

    tool_reg = ToolRegistry()
    tool_reg.register(tool_parse)
    tool_reg.register(tool_tables)
    tool_reg.register(tool_report)

    engine = ToolExecutionEngine(tool_reg)
    executor = StageExecutor(engine)

    full_p_def = PipelineDefinition(
        pipeline_id="full_resumed_pipe",
        version="1.0.0",
        name="Full Resumed Pipeline",
        description="Recovers from checkpoints and completes stage 3",
        stages=[
            PipelineStageDefinition(
                stage_id="stage_parse",
                name="Parsing",
                tool_id="parse_digital_pdf",
                stage_category=StageCategory.PARSING,
                output_keys=["parsed_pages", "char_count"],
            ),
            PipelineStageDefinition(
                stage_id="stage_tables",
                name="Table Extraction",
                tool_id="extract_table_data",
                stage_category=StageCategory.LAYOUT,
                dependencies=["stage_parse"],
                output_keys=["tables", "table_count"],
            ),
            PipelineStageDefinition(
                stage_id="stage_report",
                name="Reporting",
                tool_id="generate_report",
                stage_category=StageCategory.REPORTING,
                dependencies=["stage_tables"],
                output_keys=["generated_report"],
            ),
        ],
    )

    parent_pipeline = DocumentIntelligencePipeline(full_p_def, executor, repository=repo)
    parent_ctx = PipelineContext(
        execution_id="exec_parent_run_2",
        initial_inputs={"document_id": doc_id, "file_path": "data/raw/financial_report.pdf"},
    )

    parent_result = parent_pipeline.execute(parent_ctx, resume=True)

    # Assertions on resumption behavior:
    # 1. Pipeline reached full completion
    assert parent_result.status == PipelineStatus.COMPLETED
    assert len(parent_result.stages) == 3

    # 2. Stage 1 and Stage 2 tools were NEVER called in parent process
    assert tool_parse.invocations == 0, "Stage 1 was re-executed despite checkpoint"
    assert tool_tables.invocations == 0, "Stage 2 was re-executed despite checkpoint"

    # 3. Stage 3 tool was executed exactly once
    assert tool_report.invocations == 1, "Stage 3 should have executed"

    # 4. Context outputs restored from SQLite checkpoint
    assert parent_ctx.get("parsed_pages") == ["Page 1 text", "Page 2 text"]
    assert parent_ctx.get("char_count") == 2500
    assert parent_ctx.get("tables") == [{"id": "table_1", "rows": 4, "cols": 3}]
    assert parent_ctx.get("table_count") == 1
    assert parent_ctx.get("generated_report") == {"summary": "Generated from resumed data"}

    # 5. SQLite repository now contains all 3 stage checkpoints
    all_jobs = repo.get_document_jobs(doc_id)
    assert len(all_jobs) == 3
    final_job_stages = {j.stage for j in all_jobs}
    assert final_job_stages == {"stage_parse", "stage_tables", "stage_report"}
    assert all(j.status == "COMPLETED" for j in all_jobs)


# =============================================================================
# 2. Edge Case Tests: Corrupted, Incomplete, and Failed Checkpoints
# =============================================================================


def test_corrupted_checkpoint_recovery(tmp_path: Path) -> None:
    """Verify corrupted JSON in checkpoint is safely bypassed without crashing resumption."""
    db_path = tmp_path / "corrupt_chk.db"
    repo = SQLiteTaskRepository(str(db_path))
    doc_id = "doc_corrupt_01"

    doc = DocumentRecord(
        document_id=doc_id,
        file_hash="hash_corr_1",
        original_filename="corr.pdf",
        file_size_bytes=1024,
        mime_type="application/pdf",
        detected_format="pdf",
        storage_path="data/raw/corr.pdf",
        status=DocumentStatus.INGESTED,
        created_at=datetime.now(UTC).isoformat(),
        updated_at=datetime.now(UTC).isoformat(),
    )
    repo.save_document(doc)

    # Save a checkpoint with corrupt JSON in result_json
    corrupt_job = DocumentJobRecord(
        job_id="job_corrupt_stage1",
        document_id=doc_id,
        task_id=None,
        stage="s1",
        status="COMPLETED",
        started_at=datetime.now(UTC).isoformat(),
        completed_at=datetime.now(UTC).isoformat(),
        error_json="",
        retry_count=0,
        config_version="1.0.0",
        result_json="{This is invalid JSON {{{",
        created_at=datetime.now(UTC).isoformat(),
        updated_at=datetime.now(UTC).isoformat(),
    )
    repo.save_document_job(corrupt_job)

    tool_reg = ToolRegistry()
    t1 = SimpleStateTool("tool_s1", {"data": "s1_fresh"})
    t2 = SimpleStateTool("tool_s2", {"data": "s2_fresh"})
    tool_reg.register(t1)
    tool_reg.register(t2)
    engine = ToolExecutionEngine(tool_reg)
    executor = StageExecutor(engine)

    p_def = PipelineDefinition(
        pipeline_id="corr_pipe",
        version="1.0.0",
        name="Corrupt Test Pipe",
        description="Testing recovery with corrupt checkpoint",
        stages=[
            PipelineStageDefinition(
                stage_id="s1",
                name="S1",
                tool_id="tool_s1",
                stage_category=StageCategory.INGESTION,
                output_keys=["data"],
            ),
            PipelineStageDefinition(
                stage_id="s2",
                name="S2",
                tool_id="tool_s2",
                stage_category=StageCategory.PARSING,
                dependencies=["s1"],
                output_keys=["data"],
            ),
        ],
    )

    pipeline = DocumentIntelligencePipeline(p_def, executor, repository=repo)
    ctx = PipelineContext(execution_id="exec_corr", initial_inputs={"document_id": doc_id})

    # Resumption must succeed without raising JSONDecodeError
    res = pipeline.execute(ctx, resume=True)
    assert res.status == PipelineStatus.COMPLETED
    # s1 was recorded as completed so tool_s1 was skipped, tool_s2 executed
    assert t1.invocations == 0
    assert t2.invocations == 1


def test_failed_checkpoint_prior_to_restart_is_reexecuted(tmp_path: Path) -> None:
    """Verify that a prior failed stage is re-executed on resumption instead of skipped."""
    db_path = tmp_path / "failed_chk.db"
    repo = SQLiteTaskRepository(str(db_path))
    doc_id = "doc_failed_01"

    doc = DocumentRecord(
        document_id=doc_id,
        file_hash="hash_fail_1",
        original_filename="fail.pdf",
        file_size_bytes=1024,
        mime_type="application/pdf",
        detected_format="pdf",
        storage_path="data/raw/fail.pdf",
        status=DocumentStatus.INGESTED,
        created_at=datetime.now(UTC).isoformat(),
        updated_at=datetime.now(UTC).isoformat(),
    )
    repo.save_document(doc)

    # Save s1 as COMPLETED, s2 as FAILED
    repo.save_document_job(
        DocumentJobRecord(
            job_id="job_s1",
            document_id=doc_id,
            task_id=None,
            stage="s1",
            status="COMPLETED",
            started_at=datetime.now(UTC).isoformat(),
            completed_at=datetime.now(UTC).isoformat(),
            error_json="",
            retry_count=0,
            config_version="1.0.0",
            result_json=json.dumps({"stage1_val": "ok"}),
            created_at=datetime.now(UTC).isoformat(),
            updated_at=datetime.now(UTC).isoformat(),
        )
    )
    repo.save_document_job(
        DocumentJobRecord(
            job_id="job_s2",
            document_id=doc_id,
            task_id=None,
            stage="s2",
            status="FAILED",
            started_at=datetime.now(UTC).isoformat(),
            completed_at=datetime.now(UTC).isoformat(),
            error_json="Out of memory",
            retry_count=2,
            config_version="1.0.0",
            result_json=None,
            created_at=datetime.now(UTC).isoformat(),
            updated_at=datetime.now(UTC).isoformat(),
        )
    )

    tool_reg = ToolRegistry()
    t1 = SimpleStateTool("tool_s1", {"stage1_val": "ok"})
    t2 = SimpleStateTool("tool_s2", {"stage2_val": "recovered"})
    tool_reg.register(t1)
    tool_reg.register(t2)
    engine = ToolExecutionEngine(tool_reg)
    executor = StageExecutor(engine)

    p_def = PipelineDefinition(
        pipeline_id="recovery_pipe",
        version="1.0.0",
        name="Recovery Pipe",
        description="Testing recovery of failed stage",
        stages=[
            PipelineStageDefinition(
                stage_id="s1",
                name="S1",
                tool_id="tool_s1",
                stage_category=StageCategory.INGESTION,
                output_keys=["stage1_val"],
            ),
            PipelineStageDefinition(
                stage_id="s2",
                name="S2",
                tool_id="tool_s2",
                stage_category=StageCategory.PARSING,
                dependencies=["s1"],
                output_keys=["stage2_val"],
            ),
        ],
    )

    pipeline = DocumentIntelligencePipeline(p_def, executor, repository=repo)
    ctx = PipelineContext(execution_id="exec_rec", initial_inputs={"document_id": doc_id})

    res = pipeline.execute(ctx, resume=True)
    assert res.status == PipelineStatus.COMPLETED
    # s1 was skipped (prior completed)
    assert t1.invocations == 0
    # s2 was re-executed and succeeded
    assert t2.invocations == 1
    assert ctx.get("stage1_val") == "ok"
    assert ctx.get("stage2_val") == "recovered"


def test_cancelled_stage_prior_to_restart_is_reexecuted(tmp_path: Path) -> None:
    """Verify that a prior cancelled stage is re-executed on resumption."""
    db_path = tmp_path / "cancel_chk.db"
    repo = SQLiteTaskRepository(str(db_path))
    doc_id = "doc_cancel_01"

    doc = DocumentRecord(
        document_id=doc_id,
        file_hash="hash_canc_1",
        original_filename="cancel.pdf",
        file_size_bytes=1024,
        mime_type="application/pdf",
        detected_format="pdf",
        storage_path="data/raw/cancel.pdf",
        status=DocumentStatus.INGESTED,
        created_at=datetime.now(UTC).isoformat(),
        updated_at=datetime.now(UTC).isoformat(),
    )
    repo.save_document(doc)

    # Save s1 as CANCELLED
    repo.save_document_job(
        DocumentJobRecord(
            job_id="job_s1_canc",
            document_id=doc_id,
            task_id=None,
            stage="s1",
            status="CANCELLED",
            started_at=datetime.now(UTC).isoformat(),
            completed_at=datetime.now(UTC).isoformat(),
            error_json="User cancelled",
            retry_count=0,
            config_version="1.0.0",
            result_json=None,
            created_at=datetime.now(UTC).isoformat(),
            updated_at=datetime.now(UTC).isoformat(),
        )
    )

    tool_reg = ToolRegistry()
    t1 = SimpleStateTool("tool_s1", {"recovered": True})
    tool_reg.register(t1)
    engine = ToolExecutionEngine(tool_reg)
    executor = StageExecutor(engine)

    p_def = PipelineDefinition(
        pipeline_id="canc_pipe",
        version="1.0.0",
        name="Cancel Pipe",
        description="Testing recovery of cancelled stage",
        stages=[
            PipelineStageDefinition(
                stage_id="s1",
                name="S1",
                tool_id="tool_s1",
                stage_category=StageCategory.INGESTION,
                output_keys=["recovered"],
            )
        ],
    )

    pipeline = DocumentIntelligencePipeline(p_def, executor, repository=repo)
    ctx = PipelineContext(execution_id="exec_canc_rec", initial_inputs={"document_id": doc_id})

    res = pipeline.execute(ctx, resume=True)
    assert res.status == PipelineStatus.COMPLETED
    assert t1.invocations == 1
    assert ctx.get("recovered") is True


def test_duplicate_export_prevention_on_resumption(tmp_path: Path) -> None:
    """Verify that export stage is not duplicated if already completed in prior run."""
    db_path = tmp_path / "export_chk.db"
    repo = SQLiteTaskRepository(str(db_path))
    doc_id = "doc_export_01"

    doc = DocumentRecord(
        document_id=doc_id,
        file_hash="hash_exp_1",
        original_filename="exp.pdf",
        file_size_bytes=1024,
        mime_type="application/pdf",
        detected_format="pdf",
        storage_path="data/raw/exp.pdf",
        status=DocumentStatus.INGESTED,
        created_at=datetime.now(UTC).isoformat(),
        updated_at=datetime.now(UTC).isoformat(),
    )
    repo.save_document(doc)

    export_file = tmp_path / "final_deliverable.md"
    export_file.write_text("# Original Deliverable Content", encoding="utf-8")

    # Save s_export as COMPLETED
    repo.save_document_job(
        DocumentJobRecord(
            job_id="job_export",
            document_id=doc_id,
            task_id=None,
            stage="stage_export",
            status="COMPLETED",
            started_at=datetime.now(UTC).isoformat(),
            completed_at=datetime.now(UTC).isoformat(),
            error_json="",
            retry_count=0,
            config_version="1.0.0",
            result_json=json.dumps({"exported_path": str(export_file)}),
            created_at=datetime.now(UTC).isoformat(),
            updated_at=datetime.now(UTC).isoformat(),
        )
    )

    export_tool = SimpleStateTool(
        "export_report", {"exported_path": str(tmp_path / "overwrite.md")}
    )
    tool_reg = ToolRegistry()
    tool_reg.register(export_tool)
    engine = ToolExecutionEngine(tool_reg)
    executor = StageExecutor(engine)

    p_def = PipelineDefinition(
        pipeline_id="export_pipe",
        version="1.0.0",
        name="Export Pipe",
        description="Testing duplicate export prevention",
        stages=[
            PipelineStageDefinition(
                stage_id="stage_export",
                name="Export",
                tool_id="export_report",
                stage_category=StageCategory.EXPORT,
                output_keys=["exported_path"],
            )
        ],
    )

    pipeline = DocumentIntelligencePipeline(p_def, executor, repository=repo)
    ctx = PipelineContext(execution_id="exec_exp_rec", initial_inputs={"document_id": doc_id})

    res = pipeline.execute(ctx, resume=True)
    assert res.status == PipelineStatus.COMPLETED
    # Export tool must NOT be invoked again
    assert export_tool.invocations == 0
    # Restored path points to original deliverable
    assert ctx.get("exported_path") == str(export_file)
    assert export_file.read_text(encoding="utf-8") == "# Original Deliverable Content"
