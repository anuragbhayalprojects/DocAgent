"""Benchmark Runner for Measuring Throughput, Stage Latencies, and Resources (Phase 2E).

Profiles pipeline operations across document archetypes (digital, scanned, table-heavy,
multi-page), capturing statistical percentiles and memory footprint.
"""

from __future__ import annotations

import logging
import platform
import resource
import sys
import time
import uuid
from pathlib import Path
from typing import Any

from docagent.document_intelligence.pipeline.pipeline import DocumentIntelligencePipeline
from docagent.document_intelligence.pipeline.pipeline_context import PipelineContext
from docagent.evaluation.benchmark.models import (
    BenchmarkSummary,
    DocumentBenchmarkResult,
    LatencyDistribution,
)

logger = logging.getLogger("docagent.evaluation.benchmark.runner")


def compute_latency_distribution(latencies_ms: list[float]) -> LatencyDistribution:
    """Compute mean, median, P90, P95, P99 percentiles from a list of millisecond latencies."""
    if not latencies_ms:
        return LatencyDistribution(
            sample_count=0,
            mean_ms=0.0,
            median_ms=0.0,
            p90_ms=0.0,
            p95_ms=0.0,
            p99_ms=0.0,
            min_ms=0.0,
            max_ms=0.0,
        )

    sorted_vals = sorted(latencies_ms)
    count = len(sorted_vals)
    mean_val = sum(sorted_vals) / count

    def _percentile(p: float) -> float:
        idx = int(round(p * (count - 1)))
        return sorted_vals[min(idx, count - 1)]

    return LatencyDistribution(
        sample_count=count,
        mean_ms=mean_val,
        median_ms=_percentile(0.50),
        p90_ms=_percentile(0.90),
        p95_ms=_percentile(0.95),
        p99_ms=_percentile(0.99),
        min_ms=sorted_vals[0],
        max_ms=sorted_vals[-1],
    )


def get_current_rss_mb() -> float:
    """Get peak resident set size (RSS) in MB."""
    # macOS returns bytes, Linux returns kilobytes
    rusage = resource.getrusage(resource.RUSAGE_SELF)
    raw = rusage.ru_maxrss
    if platform.system() == "Darwin":
        return raw / (1024.0 * 1024.0)
    return raw / 1024.0


class BenchmarkRunner:
    """Orchestrates structured benchmark profiling across document archetypes."""

    def __init__(self, iterations: int = 1) -> None:
        self.iterations = max(1, iterations)

    def benchmark_document(
        self,
        document_spec: dict[str, Any],
        pipeline: DocumentIntelligencePipeline,
    ) -> DocumentBenchmarkResult:
        """Run benchmark on a single document specification across configured iterations."""
        doc_id = document_spec.get("document_id", "doc_bm")
        file_path = document_spec.get("file_path", "")
        profile = document_spec.get("profile", "standard")
        modality = document_spec.get("modality", "digital")
        page_count = max(1, document_spec.get("page_count", 1))

        p = Path(file_path)
        file_size = p.stat().st_size if p.exists() else document_spec.get("file_size_bytes", 1024)

        iteration_latencies: list[float] = []
        accumulated_stage_latencies: dict[str, list[float]] = {}
        last_error = None
        success = True

        rss_before = get_current_rss_mb()

        for _ in range(self.iterations):
            ctx = PipelineContext(
                initial_inputs={
                    "source_path": file_path,
                    "document_id": doc_id,
                    "report_type": "general_summary",
                }
            )

            start_t = time.perf_counter_ns()
            try:
                exec_result = pipeline.execute(ctx)
                dur_ms = (time.perf_counter_ns() - start_t) / 1_000_000.0
                iteration_latencies.append(dur_ms)

                for stage in exec_result.stages:
                    accumulated_stage_latencies.setdefault(stage.stage_id, []).append(
                        stage.duration_seconds * 1000.0
                    )
            except Exception as e:
                dur_ms = (time.perf_counter_ns() - start_t) / 1_000_000.0
                iteration_latencies.append(dur_ms)
                last_error = str(e)
                success = False

        rss_after = get_current_rss_mb()
        peak_rss = max(rss_before, rss_after)

        avg_total_ms = (
            sum(iteration_latencies) / len(iteration_latencies) if iteration_latencies else 0.0
        )
        avg_stage_latencies = {
            s_id: sum(lats) / len(lats) for s_id, lats in accumulated_stage_latencies.items()
        }

        return DocumentBenchmarkResult(
            document_id=doc_id,
            filename=p.name,
            file_size_bytes=file_size,
            page_count=page_count,
            modality=modality,
            profile=profile,
            total_latency_ms=avg_total_ms,
            latency_per_page_ms=avg_total_ms / page_count,
            stage_latencies_ms=avg_stage_latencies,
            peak_rss_mb=peak_rss,
            success=success,
            error_message=last_error,
        )

    def run_suite(
        self,
        document_specs: list[dict[str, Any]],
        pipeline: DocumentIntelligencePipeline,
        benchmark_id: str | None = None,
    ) -> BenchmarkSummary:
        """Run benchmark across an ensemble of document profile specifications."""
        bm_id = benchmark_id or f"bench_{uuid.uuid4().hex[:10]}"
        suite_start_mono = time.monotonic()

        logger.info(
            "Starting benchmark suite '%s' on pipeline '%s' (%d documents, %d iterations)",
            bm_id,
            pipeline.definition.pipeline_id,
            len(document_specs),
            self.iterations,
        )

        results: list[DocumentBenchmarkResult] = []
        all_total_latencies: list[float] = []
        total_pages = 0

        for spec in document_specs:
            res = self.benchmark_document(spec, pipeline)
            results.append(res)
            all_total_latencies.append(res.total_latency_ms)
            total_pages += res.page_count

        suite_duration_sec = max(0.001, time.monotonic() - suite_start_mono)
        pages_per_sec = (total_pages * self.iterations) / suite_duration_sec
        dist = compute_latency_distribution(all_total_latencies)

        env_details = {
            "python_version": sys.version.split()[0],
            "platform": platform.platform(),
            "cpu_architecture": platform.machine(),
            "processor": platform.processor(),
            "memory_constraint": "MacBook Air M5 16GB (Bounded)",
        }

        summary = BenchmarkSummary(
            benchmark_id=bm_id,
            pipeline_id=pipeline.definition.pipeline_id,
            pipeline_version=pipeline.definition.version,
            iterations_per_doc=self.iterations,
            document_count=len(document_specs),
            total_pages_processed=total_pages * self.iterations,
            total_duration_seconds=suite_duration_sec,
            overall_pages_per_second=pages_per_sec,
            latency_distribution=dist,
            per_document_results=results,
            environment=env_details,
        )

        logger.info(
            "Benchmark suite '%s' completed: %.2f pages/sec, Median latency = %.2fms",
            bm_id,
            pages_per_sec,
            dist.median_ms,
        )
        return summary

    def render_markdown(self, summary: BenchmarkSummary) -> str:
        """Render a clean Markdown performance report from a BenchmarkSummary."""
        lines = [
            f"# DocAgent Benchmark Report – `{summary.benchmark_id}`",
            "",
            f"- **Pipeline:** `{summary.pipeline_id}` (v{summary.pipeline_version})",
            f"- **Date:** {summary.timestamp.strftime('%Y-%m-%d %H:%M:%S UTC')}",
            f"- **Documents Tested:** {summary.document_count}",
            f"- **Total Pages Processed:** {summary.total_pages_processed}",
            f"- **Throughput:** **{summary.overall_pages_per_second:.2f} pages/sec**",
            f"- **Overall Duration:** {summary.total_duration_seconds:.2f}s",
            "",
            "## 1. Latency Distribution (Overall Document Time)",
            "",
            "| Statistic | Value (ms) |",
            "| :--- | :---: |",
            f"| Mean | {summary.latency_distribution.mean_ms:.2f} ms |",
            f"| Median (P50) | **{summary.latency_distribution.median_ms:.2f} ms** |",
            f"| P90 | {summary.latency_distribution.p90_ms:.2f} ms |",
            f"| P95 | {summary.latency_distribution.p95_ms:.2f} ms |",
            f"| P99 | {summary.latency_distribution.p99_ms:.2f} ms |",
            (
                f"| Min / Max | {summary.latency_distribution.min_ms:.1f} / "
                f"{summary.latency_distribution.max_ms:.1f} ms |"
            ),
            "",
            "## 2. Per-Document Archetype Breakdown",
            "",
            "| Profile | Document ID | Pages | Total (ms) | Page (ms) | Peak RSS | Status |",
            "| :--- | :--- | :---: | :---: | :---: | :---: | :---: |",
        ]

        for d in summary.per_document_results:
            status = "PASS" if d.success else "FAIL"
            rss_str = f"{d.peak_rss_mb:.1f} MB" if d.peak_rss_mb else "N/A"
            row = (
                f"| `{d.profile}` | `{d.document_id}` | {d.page_count} | "
                f"{d.total_latency_ms:.1f} | {d.latency_per_page_ms:.1f} | {rss_str} | {status} |"
            )
            lines.append(row)

        return "\n".join(lines) + "\n"
