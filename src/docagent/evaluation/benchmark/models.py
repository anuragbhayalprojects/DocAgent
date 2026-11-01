"""Domain Models for Benchmark Suite Performance and Resource Profiling (Phase 2E).

Captures high-resolution per-stage latencies, throughput, resource consumption,
and statistical percentile distributions across document profiles.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class LatencyDistribution(BaseModel):
    """Statistical percentile summary of latency timings."""

    model_config = ConfigDict(frozen=True)

    sample_count: int = Field(ge=0)
    mean_ms: float = Field(ge=0.0)
    median_ms: float = Field(ge=0.0)
    p90_ms: float = Field(ge=0.0)
    p95_ms: float = Field(ge=0.0)
    p99_ms: float = Field(ge=0.0)
    min_ms: float = Field(ge=0.0)
    max_ms: float = Field(ge=0.0)


class DocumentBenchmarkResult(BaseModel):
    """Benchmark timing and resource metrics for a single document run."""

    model_config = ConfigDict(frozen=True)

    document_id: str
    filename: str
    file_size_bytes: int = Field(ge=0)
    page_count: int = Field(ge=1)
    modality: str  # digital, scanned, mixed
    profile: str  # small, medium, scanned, mixed, table_heavy, multi_page, multi_doc
    total_latency_ms: float = Field(ge=0.0)
    latency_per_page_ms: float = Field(ge=0.0)
    stage_latencies_ms: dict[str, float] = Field(default_factory=dict)
    peak_rss_mb: float | None = None
    success: bool = True
    error_message: str | None = None


class BenchmarkSummary(BaseModel):
    """Aggregate benchmark report across all tested document profiles."""

    model_config = ConfigDict(frozen=True)

    benchmark_id: str
    pipeline_id: str
    pipeline_version: str
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    iterations_per_doc: int = Field(ge=1, default=1)
    document_count: int = Field(ge=0)
    total_pages_processed: int = Field(ge=0)
    total_duration_seconds: float = Field(ge=0.0)
    overall_pages_per_second: float = Field(ge=0.0)
    latency_distribution: LatencyDistribution
    per_document_results: list[DocumentBenchmarkResult] = Field(default_factory=list)
    environment: dict[str, Any] = Field(default_factory=dict)
