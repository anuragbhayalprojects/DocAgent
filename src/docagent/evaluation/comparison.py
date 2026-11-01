"""Evaluation Comparison and Regression Detection Engine (Phase 2E).

Enforces dataset compatibility checks and computes metric deltas between
baseline and candidate evaluation runs to prevent silent quality regressions.
"""

from __future__ import annotations

import logging

from pydantic import BaseModel, ConfigDict, Field

from docagent.evaluation.exceptions import IncompatibleDatasetError
from docagent.evaluation.models import EvaluationResult

logger = logging.getLogger("docagent.evaluation.comparison")


class MetricDelta(BaseModel):
    """Delta calculation for an individual metric between two runs."""

    model_config = ConfigDict(frozen=True)

    metric_name: str
    baseline_score: float
    candidate_score: float
    delta: float = Field(description="candidate - baseline")
    status: str = Field(description="'improved', 'regressed', or 'unchanged'")


class EvaluationComparisonReport(BaseModel):
    """Structured delta report comparing two evaluation runs."""

    model_config = ConfigDict(frozen=True)

    baseline_run_id: str
    candidate_run_id: str
    dataset_id: str
    dataset_version: str
    baseline_overall_score: float
    candidate_overall_score: float
    overall_delta: float
    metric_deltas: dict[str, MetricDelta]
    regressions: list[str]
    improvements: list[str]
    summary: str


class EvaluationComparator:
    """Compares baseline and candidate evaluation runs, detecting regressions."""

    def __init__(
        self, regression_threshold: float = -0.01, improvement_threshold: float = 0.01
    ) -> None:
        self.regression_threshold = regression_threshold
        self.improvement_threshold = improvement_threshold

    def compare(
        self, baseline: EvaluationResult, candidate: EvaluationResult
    ) -> EvaluationComparisonReport:
        """Compare two evaluation runs, enforcing dataset compatibility."""
        if baseline.dataset_id != candidate.dataset_id:
            msg = (
                f"Cannot compare runs on different datasets: "
                f"'{baseline.dataset_id}' vs '{candidate.dataset_id}'"
            )
            raise IncompatibleDatasetError(
                msg,
                details={
                    "baseline_dataset": baseline.dataset_id,
                    "candidate_dataset": candidate.dataset_id,
                },
            )

        metric_deltas: dict[str, MetricDelta] = {}
        regressions: list[str] = []
        improvements: list[str] = []

        all_metric_names = set(baseline.metric_results.keys()).union(
            set(candidate.metric_results.keys())
        )

        for name in sorted(all_metric_names):
            base_m = baseline.metric_results.get(name)
            cand_m = candidate.metric_results.get(name)

            base_score = base_m.score if base_m else 0.0
            cand_score = cand_m.score if cand_m else 0.0
            delta = cand_score - base_score

            if delta <= self.regression_threshold:
                status = "regressed"
                regressions.append(f"{name}: {delta:+.2%}")
            elif delta >= self.improvement_threshold:
                status = "improved"
                improvements.append(f"{name}: {delta:+.2%}")
            else:
                status = "unchanged"

            metric_deltas[name] = MetricDelta(
                metric_name=name,
                baseline_score=base_score,
                candidate_score=cand_score,
                delta=delta,
                status=status,
            )

        overall_delta = candidate.overall_score - baseline.overall_score
        unchanged_count = len(metric_deltas) - len(improvements) - len(regressions)
        summary = (
            f"Overall Delta: {overall_delta:+.2%} "
            f"({len(improvements)} imp, {len(regressions)} reg, {unchanged_count} same)"
        )

        return EvaluationComparisonReport(
            baseline_run_id=baseline.run_id,
            candidate_run_id=candidate.run_id,
            dataset_id=baseline.dataset_id,
            dataset_version=baseline.dataset_version,
            baseline_overall_score=baseline.overall_score,
            candidate_overall_score=candidate.overall_score,
            overall_delta=overall_delta,
            metric_deltas=metric_deltas,
            regressions=regressions,
            improvements=improvements,
            summary=summary,
        )
