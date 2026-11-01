"""Evaluation Runner for Benchmark and Capability Assessment (Phase 2E).

Coordinates dataset processing, candidate generation, deterministic scoring,
confusion matrix calculation, and structured result aggregation.
"""

from __future__ import annotations

import logging
import platform
import sys
import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from docagent.document_intelligence.pipeline.models import PipelineExecution
from docagent.document_intelligence.pipeline.pipeline import DocumentIntelligencePipeline
from docagent.document_intelligence.pipeline.pipeline_context import PipelineContext
from docagent.evaluation.metrics import calculate_classification_metrics
from docagent.evaluation.models import (
    DatasetEntry,
    EvaluationDataset,
    EvaluationMetricResult,
    EvaluationResult,
)
from docagent.evaluation.scorers import CompositeScorer

logger = logging.getLogger("docagent.evaluation.runner")


class EvaluationRunner:
    """Executes evaluation runs across dataset entries without touching production paths."""

    def __init__(
        self,
        scorer: CompositeScorer | None = None,
    ) -> None:
        self.scorer = scorer or CompositeScorer()

    def evaluate_dataset(
        self,
        dataset: EvaluationDataset,
        candidate_fn: Callable[[DatasetEntry], Any] | None = None,
        pipeline: DocumentIntelligencePipeline | None = None,
        run_id: str | None = None,
    ) -> EvaluationResult:
        """Run full evaluation on a dataset using a candidate function or pipeline."""
        actual_run_id = run_id or f"eval_run_{uuid.uuid4().hex[:12]}"
        start_mono = time.monotonic()
        start_time = datetime.now(UTC)

        logger.info(
            "Starting evaluation run '%s' on dataset '%s' (%d entries)",
            actual_run_id,
            dataset.dataset_id,
            len(dataset.entries),
        )

        all_metric_results: list[EvaluationMetricResult] = []
        entry_scores: dict[str, dict[str, float]] = {}
        classification_refs: list[str] = []
        classification_hyps: list[str] = []
        warnings: list[str] = []

        for entry in dataset.entries:
            try:
                # 1. Generate candidate output
                if candidate_fn is not None:
                    candidate = candidate_fn(entry)
                elif pipeline is not None:
                    ctx = PipelineContext(
                        initial_inputs={
                            "source_path": entry.file_path,
                            "document_id": entry.entry_id,
                        }
                    )
                    pipeline_exec = pipeline.execute(ctx)
                    candidate = self._extract_pipeline_candidate(pipeline_exec, ctx)
                else:
                    # Deterministic ground truth pass-through for self-consistency evaluation
                    candidate = entry.ground_truth

                # 2. Score candidate against ground truth
                entry_metric_results = self.scorer.score_entry(entry, candidate)
                all_metric_results.extend(entry_metric_results)

                # Track per-entry scores
                entry_scores[entry.entry_id] = {
                    r.metric_name: r.score for r in entry_metric_results
                }

                # Collect classifications for confusion matrix
                classification_refs.append(entry.ground_truth.primary_classification)
                cand_class = self._extract_classification_string(candidate)
                classification_hyps.append(cand_class or "unknown")

            except Exception as e:
                err_msg = f"Failed evaluation for entry '{entry.entry_id}': {e}"
                logger.error(err_msg)
                warnings.append(err_msg)
                entry_scores[entry.entry_id] = {"error": 0.0}

        # 3. Compute Confusion Matrix
        cm = None
        if classification_refs and classification_hyps:
            _, _, _, _, cm = calculate_classification_metrics(
                classification_refs, classification_hyps
            )

        # 4. Aggregate metrics across entries
        aggregated_metrics: dict[str, EvaluationMetricResult] = {}
        metric_groups: dict[str, list[EvaluationMetricResult]] = {}
        for r in all_metric_results:
            metric_groups.setdefault(r.metric_name, []).append(r)

        for name, group in metric_groups.items():
            avg_score = sum(g.score for g in group) / len(group)
            avg_raw = sum(g.raw_value for g in group) / len(group)
            first = group[0]
            aggregated_metrics[name] = EvaluationMetricResult(
                metric_name=name,
                category=first.category,
                score=avg_score,
                raw_value=avg_raw,
                sample_count=len(group),
                interpretation=f"Mean score across {len(group)} items: {avg_score:.2%}",
            )

        overall_score = self.scorer.compute_overall_score(list(aggregated_metrics.values()))
        duration = max(0.0, time.monotonic() - start_mono)

        env_details = {
            "python_version": sys.version.split()[0],
            "platform": platform.platform(),
            "machine": platform.machine(),
        }

        result = EvaluationResult(
            run_id=actual_run_id,
            dataset_id=dataset.dataset_id,
            dataset_version=dataset.version,
            pipeline_id=pipeline.definition.pipeline_id if pipeline else None,
            pipeline_version=pipeline.definition.version if pipeline else None,
            evaluated_at=start_time,
            duration_seconds=duration,
            document_count=len(dataset.entries),
            overall_score=overall_score,
            metric_results=aggregated_metrics,
            confusion_matrix=cm,
            entry_scores=entry_scores,
            warnings=warnings,
            environment=env_details,
        )

        logger.info(
            "Evaluation run '%s' completed in %.2fs: Overall Score = %.2%",
            actual_run_id,
            duration,
            overall_score,
        )
        return result

    def _extract_pipeline_candidate(
        self, execution: PipelineExecution, context: PipelineContext
    ) -> dict[str, Any]:
        """Consolidate pipeline execution artifacts into an evaluatable dictionary."""
        candidate: dict[str, Any] = {
            "execution_status": execution.status.value,
            "cdo": context.get("cdo"),
            "tables": context.get("tables", []),
            "values": context.get("values", []),
            "sections": context.get("sections", []),
            "document_type": context.get("document_type"),
            "full_text": context.get("full_text", ""),
            "generated_report": context.get("generated_report"),
        }
        return candidate

    def _extract_classification_string(self, candidate: Any) -> str:
        if isinstance(candidate, dict):
            return str(
                candidate.get("document_type") or candidate.get("primary_classification") or ""
            )
        if hasattr(candidate, "primary_classification"):
            return str(candidate.primary_classification)
        if hasattr(candidate, "metadata") and hasattr(candidate.metadata, "document_type"):
            return str(candidate.metadata.document_type)
        return ""
