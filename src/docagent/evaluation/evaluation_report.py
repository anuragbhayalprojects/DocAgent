"""Evaluation Report Generator for Audit and Benchmark Deliverables (Phase 2E).

Renders structured Markdown and JSON reports for evaluation runs and comparisons.
"""

from __future__ import annotations

from pathlib import Path

from docagent.evaluation.comparison import EvaluationComparisonReport
from docagent.evaluation.models import EvaluationResult


class EvaluationReportGenerator:
    """Formats evaluation results and comparison reports into Markdown or JSON."""

    def render_markdown(self, result: EvaluationResult) -> str:
        """Render an EvaluationResult as a clean Markdown report."""
        lines = [
            f"# DocAgent Evaluation Report – Run {result.run_id}",
            "",
            f"- **Dataset:** `{result.dataset_id}` (v{result.dataset_version})",
            f"- **Evaluated At:** {result.evaluated_at.strftime('%Y-%m-%d %H:%M:%S UTC')}",
            f"- **Duration:** {result.duration_seconds:.2f}s",
            f"- **Documents Evaluated:** {result.document_count}",
            f"- **Overall Quality Score:** **{result.overall_score:.2%}**",
            "",
            "## 1. Metric Breakdown",
            "",
            "| Category | Metric | Score | Raw Value | Interpretation |",
            "| :--- | :--- | :---: | :---: | :--- |",
        ]

        for m in sorted(result.metric_results.values(), key=lambda x: (x.category, x.metric_name)):
            row = (
                f"| {m.category.capitalize()} | `{m.metric_name}` | "
                f"**{m.score:.2%}** | {m.raw_value:.4f} | {m.interpretation} |"
            )
            lines.append(row)

        if result.confusion_matrix and result.confusion_matrix.labels:
            lines.extend(
                [
                    "",
                    "## 2. Classification Confusion Matrix",
                    "",
                    f"Labels: {', '.join(result.confusion_matrix.labels)}",
                    "",
                    "| Actual \\ Predicted | " + " | ".join(result.confusion_matrix.labels) + " |",
                    "| :--- | "
                    + " | ".join([":---:"] * len(result.confusion_matrix.labels))
                    + " |",
                ]
            )
            for idx, actual in enumerate(result.confusion_matrix.labels):
                row_counts = [str(cnt) for cnt in result.confusion_matrix.matrix[idx]]
                lines.append(f"| **{actual}** | " + " | ".join(row_counts) + " |")

        if result.warnings:
            lines.extend(
                [
                    "",
                    "## 3. Warnings and Anomalies",
                    "",
                ]
            )
            for w in result.warnings:
                lines.append(f"- [WARN] {w}")

        return "\n".join(lines) + "\n"

    def render_comparison_markdown(self, comp: EvaluationComparisonReport) -> str:
        """Render an EvaluationComparisonReport as a Markdown report."""
        lines = [
            "# DocAgent Evaluation Comparison Report",
            "",
            f"- **Dataset:** `{comp.dataset_id}` (v{comp.dataset_version})",
            f"- **Baseline Run:** `{comp.baseline_run_id}` ({comp.baseline_overall_score:.2%})",
            f"- **Candidate Run:** `{comp.candidate_run_id}` ({comp.candidate_overall_score:.2%})",
            f"- **Overall Delta:** **{comp.overall_delta:+.2%}**",
            f"- **Summary:** {comp.summary}",
            "",
            "## Metric Comparisons",
            "",
            "| Metric | Baseline | Candidate | Delta | Status |",
            "| :--- | :---: | :---: | :---: | :---: |",
        ]

        for name, delta in sorted(comp.metric_deltas.items()):
            status_badge = (
                "🟢 IMPROVED"
                if delta.status == "improved"
                else ("🔴 REGRESSED" if delta.status == "regressed" else "⚪ UNCHANGED")
            )
            row = (
                f"| `{name}` | {delta.baseline_score:.2%} | {delta.candidate_score:.2%} | "
                f"**{delta.delta:+.2%}** | {status_badge} |"
            )
            lines.append(row)

        if comp.regressions:
            lines.extend(["", "### Regressions Detected", ""])
            for r in comp.regressions:
                lines.append(f"- ⚠️ {r}")

        return "\n".join(lines) + "\n"

    def export_json(self, result: EvaluationResult, output_path: Path | str) -> None:
        """Export EvaluationResult as formatted JSON."""
        p = Path(output_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(result.model_dump_json(indent=2))
