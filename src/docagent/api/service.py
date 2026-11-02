"""Backend Service Layer for DocAgent API Operations (Phase 2E).

Provides secure execution submission, status queries, cancellation, dataset evaluation,
benchmarking, and two-pane workspace data generation.
"""

from __future__ import annotations

import logging
import threading
from pathlib import Path

from docagent.agent_governance.autonomy import validate_workspace_path
from docagent.api.models import (
    BenchmarkResponse,
    CancelExecutionRequest,
    CancelExecutionResponse,
    EvaluationResponse,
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
from docagent.document_intelligence.pipeline.factory import PipelineFactory
from docagent.document_intelligence.pipeline.models import PipelineExecution
from docagent.document_intelligence.pipeline.pipeline import DocumentIntelligencePipeline
from docagent.document_intelligence.pipeline.pipeline_context import PipelineContext
from docagent.document_intelligence.pipeline.stage_executor import StageExecutor
from docagent.document_intelligence.pipeline.stage_registry import StageRegistry
from docagent.document_intelligence.recipes.registry import RecipeRegistry
from docagent.document_intelligence.tools import register_all_document_tools
from docagent.evaluation.benchmark.runner import BenchmarkRunner
from docagent.evaluation.dataset_registry import DatasetRegistry
from docagent.evaluation.evaluation_runner import EvaluationRunner
from docagent.evaluation.tracking import RunTracker
from docagent.persistence.repository import DocumentRepository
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
