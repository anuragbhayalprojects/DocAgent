"""Backend Service Layer for DocAgent API Operations (Phase 2E).

Provides secure execution submission, status queries, cancellation, dataset evaluation,
benchmarking, and two-pane workspace data generation.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import re
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from docagent.agent_core.domain import TaskContext, TaskObjective
from docagent.agent_core.runtime.runtime import AgentRuntime
from docagent.agent_core.task_manager.manager import TaskManager
from docagent.agent_governance.autonomy import validate_workspace_path
from docagent.api.models import (
    AgentTaskStatusResponse,
    AgentTaskSubmissionRequest,
    AgentTaskSubmissionResponse,
    BenchmarkResponse,
    CancelExecutionRequest,
    CancelExecutionResponse,
    DocumentChatCitation,
    DocumentChatRequest,
    DocumentChatResponse,
    DocumentMetadataResponse,
    DocumentPageRenderResponse,
    DocumentUploadResponse,
    EvaluationResponse,
    ExtractedContentResponse,
    ListPipelinesResponse,
    PipelineExecutionResponse,
    StageResultResponse,
    SubmitBenchmarkRequest,
    SubmitEvaluationRequest,
    SubmitPipelineRequest,
    WorkspaceLeftPane,
    WorkspaceRightPane,
    WorkspaceViewResponse,
)
from docagent.document_intelligence.identification.modality import PDFModalityDetector
from docagent.document_intelligence.pipeline.factory import PipelineFactory
from docagent.document_intelligence.pipeline.models import PipelineExecution
from docagent.document_intelligence.pipeline.pipeline import DocumentIntelligencePipeline
from docagent.document_intelligence.pipeline.pipeline_context import PipelineContext
from docagent.document_intelligence.pipeline.stage_executor import StageExecutor
from docagent.document_intelligence.pipeline.stage_registry import StageRegistry
from docagent.document_intelligence.recipes.registry import RecipeRegistry
from docagent.document_intelligence.rendering.renderer import PDFRenderer
from docagent.document_intelligence.tools import register_all_document_tools
from docagent.evaluation.benchmark.runner import BenchmarkRunner
from docagent.evaluation.dataset_registry import DatasetRegistry
from docagent.evaluation.evaluation_runner import EvaluationRunner
from docagent.evaluation.tracking import RunTracker
from docagent.persistence.repository import DocumentRepository
from docagent.persistence.sqlite_repository import SQLiteTaskRepository
from docagent.tools.executor import ToolExecutionEngine
from docagent.tools.isolation.runner import SubprocessRunner
from docagent.tools.registry import ToolRegistry

logger = logging.getLogger("docagent.api.service")


class PipelineAPIService:
    """Service layer coordinating API requests with governed pipelines and runners."""

    def __init__(
        self,
        tool_registry: ToolRegistry | None = None,
        tool_engine: ToolExecutionEngine | None = None,
        pipeline_factory: PipelineFactory | None = None,
        recipe_registry: RecipeRegistry | None = None,
        dataset_registry: DatasetRegistry | None = None,
        repository: DocumentRepository | None = None,
        executions_dir: Path | None = None,
    ) -> None:
        self.tool_registry = tool_registry or register_all_document_tools()
        self.tool_engine = tool_engine or ToolExecutionEngine(
            self.tool_registry, subprocess_runner=SubprocessRunner()
        )
        self.pipeline_factory = pipeline_factory or PipelineFactory(
            tool_registry=self.tool_registry
        )
        self.recipe_registry = recipe_registry or RecipeRegistry()
        self.dataset_registry = dataset_registry or DatasetRegistry()
        self.repository = repository
        self.executions_dir = executions_dir or Path("data/artifacts/pipeline_executions")
        self.run_tracker = RunTracker()
        self._lock = threading.RLock()
        self._active_contexts: dict[str, PipelineContext] = {}
        self._execution_history: dict[str, PipelineExecution] = {}
        self.renderer = PDFRenderer()
        self.task_repo = SQLiteTaskRepository("data/database/docagent.db")
        self.task_manager = TaskManager(self.task_repo)
        self.agent_runtime = AgentRuntime(self.task_manager)

    def submit_pipeline_execution(self, req: SubmitPipelineRequest) -> PipelineExecutionResponse:
        """Submit and synchronously execute a document intelligence pipeline."""
        # 1. Validate workspace path constraint
        p = Path(req.source_path)
        if not p.is_absolute():
            p = (Path.cwd() / p).resolve()
        if not validate_workspace_path(str(p), is_output=False):
            raise PermissionError(
                f"Input path '{req.source_path}' violates workspace security boundaries"
            )

        # 2. Check recipe binding if specified
        pipeline_id = req.pipeline_id
        initial_params = dict(req.parameters)
        if req.recipe_id:
            recipe = self.recipe_registry.get_recipe(req.recipe_id)
            pipeline_id = recipe.pipeline_id
            for k, v in recipe.default_parameters.items():
                if k not in initial_params:
                    initial_params[k] = v

        # 3. Instantiate pipeline
        pipeline_def = self.pipeline_factory.get_pipeline(pipeline_id)
        stage_executor = StageExecutor(self.tool_engine, stage_registry=StageRegistry())
        pipeline = DocumentIntelligencePipeline(
            pipeline_def, stage_executor, repository=self.repository
        )

        initial_inputs = {
            "source_path": str(p),
            "original_filename": p.name,
            **initial_params,
        }
        context = PipelineContext(
            task_id=req.task_id,
            initial_inputs=initial_inputs,
        )

        with self._lock:
            self._active_contexts[context.execution_id] = context

        try:
            exec_res = pipeline.execute(context)
            with self._lock:
                self._execution_history[context.execution_id] = exec_res
                self._persist_execution(exec_res)
            return self._build_execution_response(exec_res)
        finally:
            with self._lock:
                self._active_contexts.pop(context.execution_id, None)

    def get_execution_status(self, execution_id: str) -> PipelineExecutionResponse:
        """Retrieve execution outcome or running status for an execution ID."""
        with self._lock:
            record = self._get_execution_record(execution_id)
            if record is not None:
                return self._build_execution_response(record)
            if execution_id in self._active_contexts:
                ctx = self._active_contexts[execution_id]
                return PipelineExecutionResponse(
                    execution_id=execution_id,
                    pipeline_id="running",
                    pipeline_version="1.0.0",
                    status="RUNNING",
                    document_id=ctx.get("document_id"),
                )
        raise KeyError(f"Execution ID '{execution_id}' not found")

    def cancel_execution(self, req: CancelExecutionRequest) -> CancelExecutionResponse:
        """Cooperatively cancel a running pipeline execution."""
        with self._lock:
            ctx = self._active_contexts.get(req.execution_id)
            if ctx:
                ctx.request_cancellation()
                return CancelExecutionResponse(
                    execution_id=req.execution_id,
                    cancelled=True,
                    message="Cancellation signal transmitted to running pipeline context",
                )
        return CancelExecutionResponse(
            execution_id=req.execution_id,
            cancelled=False,
            message="Execution not found or already completed",
        )

    def list_pipelines(self) -> ListPipelinesResponse:
        """List all available pipeline definitions."""
        definitions = self.pipeline_factory.list_pipelines()
        return ListPipelinesResponse(
            pipelines=[d.model_dump() for d in definitions],
            total_count=len(definitions),
        )

    def submit_evaluation(self, req: SubmitEvaluationRequest) -> EvaluationResponse:
        """Run evaluation benchmark against a versioned dataset."""
        dataset = self.dataset_registry.get_dataset(req.dataset_id)
        pipeline = None
        if req.pipeline_id:
            p_def = self.pipeline_factory.get_pipeline(req.pipeline_id)
            stage_exec = StageExecutor(self.tool_engine, stage_registry=StageRegistry())
            pipeline = DocumentIntelligencePipeline(p_def, stage_exec, repository=self.repository)

        runner = EvaluationRunner()
        result = runner.evaluate_dataset(dataset, pipeline=pipeline)
        self.run_tracker.save_evaluation_run(result)

        return EvaluationResponse(
            run_id=result.run_id,
            dataset_id=result.dataset_id,
            overall_score=result.overall_score,
            duration_seconds=result.duration_seconds,
            document_count=result.document_count,
            metric_results={k: v.model_dump() for k, v in result.metric_results.items()},
            confusion_matrix=result.confusion_matrix.model_dump()
            if result.confusion_matrix
            else None,
        )

    def submit_benchmark(self, req: SubmitBenchmarkRequest) -> BenchmarkResponse:
        """Run performance and throughput benchmark across document archetypes."""
        p_def = self.pipeline_factory.get_pipeline(req.pipeline_id)
        stage_exec = StageExecutor(self.tool_engine)
        pipeline = DocumentIntelligencePipeline(p_def, stage_exec, repository=self.repository)

        # Build synthetic representative document specifications for requested profiles
        specs = []
        for profile in req.profiles:
            specs.append(
                {
                    "document_id": f"doc_bm_{profile}",
                    "file_path": f"data/temporary/bm_{profile}.pdf",
                    "profile": profile,
                    "modality": "scanned" if "scanned" in profile else "digital",
                    "page_count": 5 if "multi" in profile else 2,
                }
            )

        runner = BenchmarkRunner(iterations=req.iterations)
        summary = runner.run_suite(specs, pipeline)

        return BenchmarkResponse(
            benchmark_id=summary.benchmark_id,
            pipeline_id=summary.pipeline_id,
            overall_pages_per_second=summary.overall_pages_per_second,
            total_duration_seconds=summary.total_duration_seconds,
            latency_distribution=summary.latency_distribution.model_dump(),
            per_document_results=[d.model_dump() for d in summary.per_document_results],
        )

    def get_workspace_view(self, execution_id: str) -> WorkspaceViewResponse:
        """Construct the two-pane workspace representation payload."""
        with self._lock:
            exec_res = self._get_execution_record(execution_id)
            if exec_res is None:
                raise KeyError(f"Execution ID '{execution_id}' not found")

        doc_id = exec_res.document_id or "doc_unknown"
        stage_statuses = {s.stage_id: s.status.value for s in exec_res.stages}

        # Build Left Pane (original document visual inspection)
        left_pane = WorkspaceLeftPane(
            document_id=doc_id,
            filename=exec_res.metadata.get("summary", {}).get("original_filename", f"{doc_id}.pdf"),
            page_count=int(exec_res.metadata.get("summary", {}).get("page_count", 1)),
            modality=str(exec_res.metadata.get("summary", {}).get("modality", "digital")),
            pages=[{"page_number": 1, "width": 612, "height": 792}],
        )

        # Build Right Pane (extracted text, tables, findings, citations)
        right_pane = WorkspaceRightPane(
            sections=[],
            tables=[],
            findings=[],
            citations=[],
            limitations=[
                "Local-first document intelligence; all extractions grounded in document evidence."
            ],
        )

        return WorkspaceViewResponse(
            execution_id=execution_id,
            status=exec_res.status.value,
            stage_statuses=stage_statuses,
            left_pane=left_pane,
            right_pane=right_pane,
            available_deliverables=list(exec_res.artifacts.keys()),
        )

    def _build_execution_response(self, exec_res: PipelineExecution) -> PipelineExecutionResponse:
        """Helper to convert PipelineExecution to PipelineExecutionResponse."""
        stages_resp = [
            StageResultResponse(
                stage_id=s.stage_id,
                stage_name=s.stage_name,
                status=s.status.value,
                duration_seconds=s.duration_seconds,
                tool_id=s.tool_id,
                output_keys=s.output_keys,
                error_message=s.error_message,
            )
            for s in exec_res.stages
        ]
        return PipelineExecutionResponse(
            execution_id=exec_res.execution_id,
            pipeline_id=exec_res.pipeline_id,
            pipeline_version=exec_res.pipeline_version,
            status=exec_res.status.value,
            document_id=exec_res.document_id,
            duration_seconds=exec_res.duration_seconds,
            stages=stages_resp,
            artifacts={k: v.model_dump() for k, v in exec_res.artifacts.items()},
            errors=exec_res.errors,
            warnings=exec_res.warnings,
        )

    def _persist_execution(self, exec_res: PipelineExecution) -> None:
        """Persist execution record to disk for durability across process restarts."""
        try:
            self.executions_dir.mkdir(parents=True, exist_ok=True)
            p = self.executions_dir / f"{exec_res.execution_id}.json"
            p.write_text(exec_res.model_dump_json(indent=2), encoding="utf-8")
        except Exception as e:
            logger.warning("Failed to persist execution record '%s': %s", exec_res.execution_id, e)

    def _get_execution_record(self, execution_id: str) -> PipelineExecution | None:
        """Fetch execution record from in-memory cache or persisted storage."""
        if execution_id in self._execution_history:
            return self._execution_history[execution_id]
        p = self.executions_dir / f"{execution_id}.json"
        if p.exists():
            try:
                record = PipelineExecution.model_validate_json(p.read_text(encoding="utf-8"))
                self._execution_history[execution_id] = record
                return record
            except Exception as e:
                logger.warning("Failed to load persisted execution '%s': %s", execution_id, e)
        return None

    # --- End-to-End Application Service Methods ---

    def _find_document_path(self, document_id: str) -> Path | None:
        """Locate source PDF file by document ID or hash prefix."""
        clean_id = document_id.removeprefix("doc_")
        search_dirs = [
            Path("data/raw"),
            Path("data/sample_documents/legal"),
            Path("data/sample_documents/financial"),
            Path("data/processed"),
        ]
        for sdir in search_dirs:
            if not sdir.exists():
                continue
            for f in sdir.rglob("*.pdf"):
                if clean_id in f.name:
                    return f
        return None

    def _find_cdo_path(self, document_id: str) -> Path | None:
        """Locate CDO JSON artifact by document ID."""
        clean_id = document_id.removeprefix("doc_")
        candidates = [
            Path(f"data/processed/doc_{clean_id}_cdo.json"),
            Path(f"data/artifacts/cdos/doc_{clean_id}.json"),
            Path(f"data/processed/{clean_id}_cdo.json"),
        ]
        for c in candidates:
            if c.exists():
                return c
        for p in Path("data/artifacts/cdos").glob(f"*{clean_id}*.json"):
            return p
        for p in Path("data/processed").glob(f"*{clean_id}*cdo*.json"):
            return p
        return None

    def _find_extraction_path(self, document_id: str) -> Path | None:
        """Locate extraction JSON artifact by document ID."""
        clean_id = document_id.removeprefix("doc_")
        candidate = Path(f"data/artifacts/extractions/doc_{clean_id}.json")
        if candidate.exists():
            return candidate
        for p in Path("data/artifacts/extractions").glob(f"*{clean_id}*.json"):
            return p
        return None

    def upload_document(
        self, file_bytes: bytes, filename: str, pipeline_id: str | None = None
    ) -> DocumentUploadResponse:
        """Process and register an uploaded PDF document."""
        if not file_bytes:
            raise ValueError("Uploaded file is empty")
        if not file_bytes.startswith(b"%PDF-"):
            raise ValueError("Invalid file format: File must be a valid PDF starting with '%PDF-'")
        if len(file_bytes) > 50 * 1024 * 1024:
            raise ValueError("File exceeds maximum size limit of 50 MB")

        content_hash = hashlib.sha256(file_bytes).hexdigest()
        clean_filename = re.sub(r"[^a-zA-Z0-9_.-]", "_", filename or "document.pdf")
        doc_id = f"doc_{content_hash[:16]}"

        raw_dir = Path("data/raw")
        raw_dir.mkdir(parents=True, exist_ok=True)
        target_path = raw_dir / f"{content_hash[:16]}_{clean_filename}"
        target_path.write_bytes(file_bytes)

        inspection = PDFModalityDetector.inspect_pdf(target_path)
        if not inspection.is_readable:
            raise ValueError(f"Uploaded PDF is corrupted: {inspection.error_message}")

        # Execute standard extraction pipeline to build CDO synchronously
        pipeline_req = SubmitPipelineRequest(
            source_path=str(target_path),
            pipeline_id=pipeline_id or "standard_document_pipeline",
        )
        self.submit_pipeline_execution(pipeline_req)
        cdo_exists = self._find_cdo_path(doc_id) is not None

        return DocumentUploadResponse(
            document_id=doc_id,
            filename=clean_filename,
            content_hash=content_hash,
            file_size_bytes=len(file_bytes),
            page_count=inspection.page_count,
            storage_path=str(target_path),
            modality=inspection.modality.value,
            cdo_available=cdo_exists,
            uploaded_at=datetime.now(UTC).isoformat(),
        )

    def render_page(
        self, document_id: str, page_number: int, dpi: int = 150
    ) -> tuple[bytes, DocumentPageRenderResponse]:
        """Render a single page of a document to PNG image bytes and metadata."""
        doc_path = self._find_document_path(document_id)
        if not doc_path:
            raise FileNotFoundError(f"Source document not found for ID '{document_id}'")

        rendered = self.renderer.render_page(doc_path, page_number=page_number, dpi=dpi)
        img_bytes = Path(rendered.image_path).read_bytes()
        b64_data = base64.b64encode(img_bytes).decode("ascii")

        resp = DocumentPageRenderResponse(
            document_id=document_id,
            page_number=page_number,
            width_pts=float(rendered.width_px) / (dpi / 72.0),
            height_pts=float(rendered.height_px) / (dpi / 72.0),
            dpi=dpi,
            image_data_base64=b64_data,
            image_path=str(rendered.image_path),
        )
        return img_bytes, resp

    def get_document_metadata(self, document_id: str) -> DocumentMetadataResponse:
        """Fetch document registration and metadata."""
        doc_path = self._find_document_path(document_id)
        if not doc_path:
            raise FileNotFoundError(f"Document not found for ID '{document_id}'")

        cdo_path = self._find_cdo_path(document_id)
        inspection = PDFModalityDetector.inspect_pdf(doc_path)
        content_hash = hashlib.sha256(doc_path.read_bytes()).hexdigest()

        domain = None
        doc_type = None
        if cdo_path and cdo_path.exists():
            try:
                cdo = json.loads(cdo_path.read_text(encoding="utf-8"))
                meta = cdo.get("metadata") or {}
                domain = meta.get("domain")
                doc_type = meta.get("document_type")
            except Exception:
                pass

        return DocumentMetadataResponse(
            document_id=document_id,
            filename=doc_path.name,
            content_hash=content_hash,
            file_size_bytes=doc_path.stat().st_size,
            page_count=inspection.page_count,
            modality=inspection.modality.value,
            domain=domain,
            document_type=doc_type,
            has_cdo=cdo_path is not None,
        )

    def get_extracted_content(self, document_id: str) -> ExtractedContentResponse:
        """Retrieve complete extracted intelligence including sections, tables, and raw views."""
        cdo_path = self._find_cdo_path(document_id)
        ext_path = self._find_extraction_path(document_id)
        doc_path = self._find_document_path(document_id)

        filename = doc_path.name if doc_path else f"{document_id}.pdf"
        page_count = 0
        sections: list[dict[str, Any]] = []
        tables: list[dict[str, Any]] = []
        cdo_data: dict[str, Any] | None = None
        warnings: list[str] = []

        if cdo_path and cdo_path.exists():
            try:
                cdo_data = json.loads(cdo_path.read_text(encoding="utf-8"))
                structure = cdo_data.get("structure") or {}
                raw_sections = structure.get("sections") or []
                for s in raw_sections:
                    sections.append(
                        {
                            "section_id": s.get("section_id") or str(uuid.uuid4())[:8],
                            "title": s.get("title", "Untitled Section"),
                            "level": s.get("level", 1),
                            "page_number": s.get("page_number", 1),
                            "content": s.get("content", ""),
                        }
                    )
                tables = cdo_data.get("tables") or []
                meta = cdo_data.get("metadata") or {}
                page_count = meta.get("page_count") or len(cdo_data.get("pages") or [])
            except Exception as e:
                warnings.append(f"Failed to parse CDO: {e}")

        # Also pull extracted tables and blocks if CDO had fewer tables
        if ext_path and ext_path.exists():
            try:
                ext_data = json.loads(ext_path.read_text(encoding="utf-8"))
                if not page_count:
                    page_count = ext_data.get("page_count", 0)
                ext_tables = []
                for p in ext_data.get("pages") or []:
                    p_num = p.get("page_number", 1)
                    for t in p.get("tables") or []:
                        t_copy = dict(t)
                        t_copy["page_number"] = p_num
                        ext_tables.append(t_copy)
                if len(ext_tables) > len(tables):
                    tables = ext_tables
            except Exception as e:
                warnings.append(f"Failed to parse extraction artifact: {e}")

        # Generate markdown from sections and tables
        md_lines = [f"# Extracted Intelligence: {filename}\n"]
        if sections:
            md_lines.append("## Table of Contents / Key Sections\n")
            for s in sections:
                md_lines.append(f"- **{s['title']}** (Page {s['page_number']})")
            md_lines.append("\n---\n")
            for s in sections:
                md_lines.append(f"### {s['title']} (Page {s['page_number']})\n")
                if s.get("content"):
                    md_lines.append(f"{s['content']}\n")
        if tables:
            md_lines.append(f"\n## Extracted Tables ({len(tables)} tables found)\n")
            for idx, t in enumerate(tables[:20], start=1):
                p_num = t.get("page_number", "?")
                md_lines.append(f"### Table {idx} (Page {p_num})\n")
                rows = t.get("rows") or t.get("data") or []
                for r in rows[:10]:
                    if isinstance(r, list):
                        md_lines.append("| " + " | ".join(str(cell) for cell in r) + " |")
                md_lines.append("\n")

        raw_md = "\n".join(md_lines)
        return ExtractedContentResponse(
            document_id=document_id,
            filename=filename,
            page_count=page_count,
            sections=sections,
            tables=tables,
            raw_markdown=raw_md,
            raw_json=cdo_data,
            warnings=warnings,
        )

    def submit_agent_task(self, req: AgentTaskSubmissionRequest) -> AgentTaskSubmissionResponse:
        """Submit natural language task to Agent Core."""
        obj = TaskObjective(
            description=req.objective_description,
            deliverable_format=req.deliverable_format or "json",
            constraints=[],
            success_criteria=[],
        )
        ctx = TaskContext(
            document_ids=req.document_ids,
            metadata=req.parameters,
        )
        task = self.task_manager.create_task(objective=obj, context=ctx)

        try:
            executed_task = self.agent_runtime.run_task(task.task_id)
            status_val = executed_task.status.value
        except Exception as e:
            logger.error("Task execution failed: %s", e)
            status_val = "FAILED"

        return AgentTaskSubmissionResponse(
            task_id=task.task_id,
            status=status_val,
            objective=req.objective_description,
            document_ids=req.document_ids,
            created_at=task.created_at.isoformat(),
        )

    def get_agent_task_status(self, task_id: str) -> AgentTaskStatusResponse:
        """Query task lifecycle and execution state."""
        task = self.task_manager.get_task_or_raise(task_id)
        steps = []
        if task.plan:
            for s in task.plan.steps:
                steps.append(
                    {
                        "step_id": s.step_id,
                        "name": s.name,
                        "operation": s.operation,
                        "status": s.status.value,
                        "retry_count": s.retry_count,
                    }
                )
        return AgentTaskStatusResponse(
            task_id=task.task_id,
            status=task.status.value,
            progress_percent=task.progress_percent,
            steps=steps,
            result=task.result.model_dump() if task.result else None,
            errors=[e.message for e in task.errors],
        )

    def chat_with_document(self, req: DocumentChatRequest) -> DocumentChatResponse:
        """Grounded Q&A over full document context citing exact pages and bounding boxes."""
        ext_content = self.get_extracted_content(req.document_id)
        ext_path = self._find_extraction_path(req.document_id)
        ext_data = (
            json.loads(ext_path.read_text(encoding="utf-8"))
            if ext_path and ext_path.exists()
            else {}
        )

        query = req.question.strip()
        query_terms = [t.lower() for t in re.findall(r"\w+", query) if len(t) > 2]

        matches: list[dict[str, Any]] = []

        # 1. Search text blocks with exact bounding boxes
        for p in ext_data.get("pages") or []:
            p_num = p.get("page_number", 1)
            w_pts = p.get("width_pts") or 595.0
            h_pts = p.get("height_pts") or 842.0

            for b in p.get("blocks") or []:
                text = b.get("text") or ""
                text_lower = text.lower()
                score = 0
                for term in query_terms:
                    if term in text_lower:
                        score += 3
                if query.lower() in text_lower:
                    score += 15

                if score > 0:
                    raw_bbox = b.get("bbox")
                    norm_bbox = None
                    if raw_bbox and isinstance(raw_bbox, dict):
                        l_val = raw_bbox.get("l", 0.0)
                        b_val = raw_bbox.get("b", 0.0)
                        r_val = raw_bbox.get("r", 0.0)
                        t_val = raw_bbox.get("t", 0.0)
                        norm_bbox = {
                            "l": l_val,
                            "b": b_val,
                            "r": r_val,
                            "t": t_val,
                            "left_pct": max(0.0, min(100.0, (l_val / w_pts) * 100)),
                            "top_pct": max(0.0, min(100.0, ((h_pts - t_val) / h_pts) * 100)),
                            "width_pct": max(0.0, min(100.0, ((r_val - l_val) / w_pts) * 100)),
                            "height_pct": max(0.0, min(100.0, ((t_val - b_val) / h_pts) * 100)),
                        }

                    matches.append(
                        {
                            "score": score,
                            "page_number": p_num,
                            "text": text,
                            "bbox": norm_bbox,
                            "element_type": "text_block",
                            "element_id": b.get("block_id"),
                        }
                    )

        # 2. Search sections
        for s in ext_content.sections:
            title = s.get("title", "")
            content = s.get("content", "")
            combined = f"{title} {content}".lower()
            score = sum(4 for term in query_terms if term in combined)
            if query.lower() in combined:
                score += 20
            if score > 0:
                matches.append(
                    {
                        "score": score,
                        "page_number": s.get("page_number", 1),
                        "text": f"{title}: {content[:200]}",
                        "bbox": None,
                        "element_type": "section",
                        "element_id": s.get("section_id"),
                    }
                )

        # Sort matches by relevance score
        matches.sort(key=lambda m: m["score"], reverse=True)

        citations: list[DocumentChatCitation] = []
        relevant_sections: list[str] = []
        relevant_tables: list[str] = []

        top_matches = matches[:5]
        for idx, m in enumerate(top_matches, start=1):
            citations.append(
                DocumentChatCitation(
                    citation_id=f"cit_{idx}",
                    page_number=m["page_number"],
                    bounding_box=m["bbox"],
                    source_text=m["text"][:300],
                    element_type=m["element_type"],
                    element_id=m["element_id"],
                    confidence=min(1.0, 0.7 + (m["score"] * 0.02)),
                )
            )
            if m["element_type"] == "section" and m["text"] not in relevant_sections:
                relevant_sections.append(m["text"][:50])

        if not citations:
            answer = (
                f"I searched the full document ({ext_content.filename}, "
                f"{ext_content.page_count} pages), but could not find explicit mentions "
                f"answering '{query}'. Please verify the term or inspect the complete "
                "extracted sections in the Right Pane."
            )
            confidence = 0.0
        else:
            primary = citations[0]
            answer = (
                f"Based on **Page {primary.page_number}** of {ext_content.filename} "
                f"[{primary.element_type.replace('_', ' ').title()}]:\n\n"
                f'> "{primary.source_text.strip()}"\n\n'
            )
            if len(citations) > 1:
                other_pages = sorted({c.page_number for c in citations[1:]})
                answer += (
                    "Additional related references were identified on Page(s) "
                    + ", ".join(str(p) for p in other_pages)
                    + "."
                )
            confidence = primary.confidence or 0.95

        return DocumentChatResponse(
            document_id=req.document_id,
            question=query,
            answer=answer,
            citations=citations,
            relevant_sections=relevant_sections,
            relevant_tables=relevant_tables,
            confidence=confidence,
            mode="deterministic_grounded",
        )
