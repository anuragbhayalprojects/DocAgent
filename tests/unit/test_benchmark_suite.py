"""Unit tests for Phase 2E Benchmark Suite, Profiler, and Latency Distribution."""

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from docagent.document_intelligence.pipeline.models import (
    PipelineDefinition,
    PipelineExecution,
    PipelineStatus,
    StageExecution,
    StageStatus,
)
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


def test_compute_latency_distribution_empty() -> None:
    """Verify latency distribution on empty samples returns zeros."""
    dist = compute_latency_distribution([])
    assert dist.sample_count == 0
    assert dist.mean_ms == 0.0
    assert dist.median_ms == 0.0
    assert dist.p90_ms == 0.0
    assert dist.p95_ms == 0.0
    assert dist.p99_ms == 0.0
    assert dist.min_ms == 0.0
    assert dist.max_ms == 0.0


def test_compute_latency_distribution_statistics() -> None:
    """Verify statistical correctness of latency distribution percentiles."""
    # 10 samples: 10, 20, 30, ..., 100
    latencies = [10.0 * i for i in range(1, 11)]
    dist = compute_latency_distribution(latencies)

    assert dist.sample_count == 10
    assert dist.mean_ms == pytest.approx(55.0)
    assert dist.min_ms == 10.0
    assert dist.max_ms == 100.0
    # Median of [10..100]: idx = round(0.5 * 9) = 4 -> 50.0
    assert dist.median_ms == pytest.approx(50.0)
    # P90 at idx 8 = 90.0
    assert dist.p90_ms == pytest.approx(90.0)
    assert dist.p95_ms == pytest.approx(100.0)
    assert dist.p99_ms == pytest.approx(100.0)


def test_get_current_rss_mb() -> None:
    """Verify RSS query returns valid non-negative memory footprint in MB."""
    rss = get_current_rss_mb()
    assert isinstance(rss, float)
    assert rss > 0.0


def test_benchmark_models_validation() -> None:
    """Verify DocumentBenchmarkResult and BenchmarkSummary validation."""
    doc_result = DocumentBenchmarkResult(
        document_id="doc_bm_01",
        filename="sample.pdf",
        file_size_bytes=2048,
        page_count=4,
        modality="digital",
        profile="standard",
        total_latency_ms=120.0,
        latency_per_page_ms=30.0,
        stage_latencies_ms={"parse": 80.0, "cdo": 40.0},
        peak_rss_mb=128.5,
        success=True,
    )

    assert doc_result.document_id == "doc_bm_01"
    assert doc_result.page_count == 4
    assert doc_result.latency_per_page_ms == 30.0

    summary = BenchmarkSummary(
        benchmark_id="bm_test_01",
        pipeline_id="standard_document_pipeline",
        pipeline_version="1.0.0",
        iterations_per_doc=2,
        document_count=1,
        total_pages_processed=8,
        total_duration_seconds=0.5,
        overall_pages_per_second=16.0,
        latency_distribution=compute_latency_distribution([120.0]),
        per_document_results=[doc_result],
    )

    assert summary.benchmark_id == "bm_test_01"
    assert summary.overall_pages_per_second == 16.0
    assert len(summary.per_document_results) == 1


def test_benchmark_runner_single_document_and_suite(tmp_path: Path) -> None:
    """Verify BenchmarkRunner executes benchmark runs across document specifications."""
    test_file = tmp_path / "test_doc.txt"
    test_file.write_text("Test document content for benchmark profiling.", encoding="utf-8")

    # Mock Pipeline
    mock_pipeline = MagicMock()
    mock_pipeline.definition = PipelineDefinition(
        pipeline_id="bench_pipeline",
        version="1.0.0",
        name="Benchmark Pipeline",
        description="Testing pipeline",
        stages=[],
    )

    # Return mock execution result
    stage_exec = StageExecution(
        stage_id="stage_parse",
        stage_name="Parse Text",
        tool_id="parse_text",
        status=StageStatus.COMPLETED,
        duration_seconds=0.05,
    )
    mock_pipeline.execute.return_value = PipelineExecution(
        execution_id="exec_bm_01",
        pipeline_id="bench_pipeline",
        pipeline_version="1.0.0",
        status=PipelineStatus.COMPLETED,
        duration_seconds=0.05,
        stages=[stage_exec],
    )

    runner = BenchmarkRunner(iterations=2)

    # 1. Single document benchmark
    spec = {
        "document_id": "doc_test_01",
        "file_path": str(test_file),
        "profile": "digital_standard",
        "modality": "digital",
        "page_count": 2,
    }

    doc_result = runner.benchmark_document(spec, mock_pipeline)
    assert doc_result.document_id == "doc_test_01"
    assert doc_result.page_count == 2
    assert doc_result.success is True
    assert doc_result.total_latency_ms >= 0.0
    assert "stage_parse" in doc_result.stage_latencies_ms
    assert mock_pipeline.execute.call_count == 2

    # 2. Benchmark Suite
    specs = [
        spec,
        {
            "document_id": "doc_test_02",
            "file_path": str(test_file),
            "profile": "table_heavy",
            "modality": "digital",
            "page_count": 5,
        },
    ]

    summary = runner.run_suite(specs, mock_pipeline, benchmark_id="bm_suite_01")
    assert summary.benchmark_id == "bm_suite_01"
    assert summary.document_count == 2
    assert summary.total_pages_processed == (2 + 5) * 2  # 7 pages * 2 iterations = 14
    assert summary.overall_pages_per_second > 0.0
    assert len(summary.per_document_results) == 2

    # 3. Markdown Render
    md_report = runner.render_markdown(summary)
    assert "# DocAgent Benchmark Report – `bm_suite_01`" in md_report
    assert "bench_pipeline" in md_report
    assert "Latency Distribution" in md_report
    assert "`table_heavy`" in md_report
    assert "PASS" in md_report


def test_benchmark_runner_handles_execution_failure() -> None:
    """Verify BenchmarkRunner gracefully captures pipeline execution failures."""
    mock_pipeline = MagicMock()
    mock_pipeline.definition = PipelineDefinition(
        pipeline_id="failing_pipeline",
        version="1.0.0",
        name="Failing Pipeline",
        description="Testing error handling",
        stages=[],
    )
    mock_pipeline.execute.side_effect = RuntimeError("Simulated stage processing failure")

    runner = BenchmarkRunner(iterations=1)
    spec = {
        "document_id": "doc_fail_01",
        "file_path": "data/raw/missing.pdf",
        "profile": "scanned_broken",
        "page_count": 1,
    }

    result = runner.benchmark_document(spec, mock_pipeline)
    assert result.document_id == "doc_fail_01"
    assert result.success is False
    assert "Simulated stage processing failure" in str(result.error_message)
