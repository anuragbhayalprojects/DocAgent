"""Benchmark Suite for Document Intelligence Engine Performance (Phase 2E).

Exports benchmarking models, runner, latency distribution, and reporters.
"""

from docagent.evaluation.benchmark.models import (
    BenchmarkSummary,
    DocumentBenchmarkResult,
    LatencyDistribution,
)
from docagent.evaluation.benchmark.runner import (
    BenchmarkRunner,
    compute_latency_distribution,
    get_current_rss_mb,
)

__all__ = [
    "BenchmarkRunner",
    "BenchmarkSummary",
    "DocumentBenchmarkResult",
    "LatencyDistribution",
    "compute_latency_distribution",
    "get_current_rss_mb",
]
