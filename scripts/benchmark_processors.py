#!/usr/bin/env python3
"""DocAgent Stage 3 — Processor Execution Benchmark.

Empirically measures actual performance of each document AI processor on
representative pages from the Jio FY25-26 annual report and the Startup SHA.

Usage:
    .venv/bin/python scripts/benchmark_processors.py [--pages PAGES] [--output OUTPUT]

    --pages  comma-separated page numbers to benchmark (default: 1,12,13)
    --output output JSON path (default: data/artifacts/processor_benchmark.json)

Hardware assumed: MacBook Air M5, 16 GB unified memory.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
import tracemalloc
from pathlib import Path
from typing import Any

# Ensure project src is on path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("benchmark")

# ---------------------------------------------------------------------------
# Document test fixtures
# ---------------------------------------------------------------------------
DOCUMENTS = {
    "jio_fy25_26": {
        "path": "data/raw/0e13ec139c01cccf_jio_platforms_fy25_26.pdf",
        "label": "Jio Platforms FY 2025-26 Annual Report",
        "benchmark_pages": [1, 12, 13],
    },
    "startup_sha": {
        "path": "data/raw/b94e6b7d7915f5ef_startup_founders_sha.pdf",
        "label": "Startup India Founders SHA",
        "benchmark_pages": [1, 12],
    },
}


# ---------------------------------------------------------------------------
# Benchmark helpers
# ---------------------------------------------------------------------------

def _measure_native_pdfium(pdf_path: str, page_number: int) -> dict[str, Any]:
    """Benchmark native PDFium extraction via NativePDFParser."""
    try:
        from docagent.document_intelligence.extraction.native_parser import NativePDFParser

        parser = NativePDFParser()
        tracemalloc.start()
        t0 = time.perf_counter()
        ep = parser.parse_pdf(pdf_path)
        # find the requested page
        page = next((p for p in ep.pages if p.page_number == page_number), None)
        dur_ms = (time.perf_counter() - t0) * 1000
        current, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()

        if page is None:
            return {
                "processor": "native_pdfium",
                "status": "page_not_found",
                "duration_ms": round(dur_ms, 1),
            }

        return {
            "processor": "native_pdfium",
            "status": "executed",
            "duration_ms": round(dur_ms, 1),
            "peak_memory_mb": round(peak / 1024**2, 1),
            "blocks_detected": len(page.blocks),
            "tables_detected": len(page.tables),
            "chars_extracted": sum(len(b.text) for b in page.blocks),
            "errors": None,
        }
    except Exception as e:
        return {"processor": "native_pdfium", "status": "error", "errors": str(e)}


def _measure_surya(pdf_path: str, page_number: int, page_dims: tuple[float, float]) -> dict[str, Any]:
    """Benchmark Surya adapter execution on a single page."""
    try:
        from docagent.document_intelligence.processors.surya_adapter import SuryaDocumentAIAdapter
        from docagent.document_intelligence.processors.base import ProcessorOperation, ProcessorStatus

        adapter = SuryaDocumentAIAdapter()
        if not adapter.is_available():
            return {"processor": "surya", "status": "unavailable", "errors": "surya not installed"}

        ops = [ProcessorOperation.LAYOUT_ANALYSIS, ProcessorOperation.TABLE_RECOGNITION]

        tracemalloc.start()
        t0 = time.perf_counter()
        result = adapter.process_page(
            pdf_path=pdf_path,
            page_number=page_number,
            page_width=page_dims[0],
            page_height=page_dims[1],
            operations=ops,
        )
        dur_ms = (time.perf_counter() - t0) * 1000
        current, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()

        return {
            "processor": "surya",
            "status": result.status.value,
            "duration_ms": round(dur_ms, 1),
            "peak_memory_mb": round(peak / 1024**2, 1),
            "layout_regions_detected": len(result.layout_regions),
            "blocks_detected": len(result.blocks),
            "tables_detected": len(result.tables),
            "execution_notes": result.execution_notes,
            "errors": result.error_details,
        }
    except Exception as e:
        return {"processor": "surya", "status": "error", "errors": str(e)}


def _measure_marker(pdf_path: str, page_number: int, page_dims: tuple[float, float]) -> dict[str, Any]:
    """Benchmark Marker adapter execution on a single page."""
    try:
        from docagent.document_intelligence.processors.marker_adapter import MarkerPipelineAdapter
        from docagent.document_intelligence.processors.base import ProcessorStatus

        adapter = MarkerPipelineAdapter(mode="balanced")
        if not adapter.is_available():
            return {"processor": "marker", "status": "unavailable", "errors": "marker not installed"}

        tracemalloc.start()
        t0 = time.perf_counter()
        result = adapter.process_page(
            pdf_path=pdf_path,
            page_number=page_number,
            page_width=page_dims[0],
            page_height=page_dims[1],
        )
        dur_ms = (time.perf_counter() - t0) * 1000
        current, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()

        return {
            "processor": "marker",
            "status": result.status.value,
            "duration_ms": round(dur_ms, 1),
            "peak_memory_mb": round(peak / 1024**2, 1),
            "blocks_detected": len(result.blocks),
            "tables_detected": len(result.tables),
            "markdown_chars": len(result.markdown or ""),
            "execution_notes": result.execution_notes,
            "errors": result.error_details,
        }
    except Exception as e:
        return {"processor": "marker", "status": "error", "errors": str(e)}


def _measure_chandra(pdf_path: str, page_number: int) -> dict[str, Any]:
    """Benchmark Chandra OCR 2 — documents availability / vLLM endpoint status."""
    try:
        from docagent.document_intelligence.processors.chandra_adapter import ChandraOCR2Adapter

        adapter = ChandraOCR2Adapter()
        available = adapter.is_available()
        if not available:
            return {
                "processor": "chandra_ocr_2",
                "status": "unavailable",
                "limitation": (
                    "Chandra OCR 2 requires a running vLLM endpoint at $VLLM_API_BASE "
                    "(default: http://localhost:8000/v1). No local vLLM server detected. "
                    "This is expected on Apple Silicon without explicit vLLM deployment. "
                    "To enable: set VLLM_API_BASE env variable to a running vLLM endpoint."
                ),
                "errors": None,
            }

        tracemalloc.start()
        t0 = time.perf_counter()
        result = adapter.process_page(pdf_path=pdf_path, page_number=page_number)
        dur_ms = (time.perf_counter() - t0) * 1000
        current, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()

        return {
            "processor": "chandra_ocr_2",
            "status": result.status.value,
            "duration_ms": round(dur_ms, 1),
            "peak_memory_mb": round(peak / 1024**2, 1),
            "blocks_detected": len(result.blocks),
            "tables_detected": len(result.tables),
            "errors": result.error_details,
        }
    except Exception as e:
        return {"processor": "chandra_ocr_2", "status": "error", "errors": str(e)}


def _get_page_dims(pdf_path: str, page_number: int) -> tuple[float, float]:
    """Return (width_pts, height_pts) for a page using PDFium."""
    try:
        import pypdfium2 as pdfium

        doc = pdfium.PdfDocument(pdf_path)
        page = doc.get_page(page_number - 1)
        return page.get_width(), page.get_height()
    except Exception:
        return 595.28, 841.89  # A4 fallback


def _measure_routing(pdf_path: str, page_number: int) -> dict[str, Any]:
    """Run the intelligent router on a page and report the decision."""
    try:
        from docagent.document_intelligence.extraction.native_parser import NativePDFParser
        from docagent.document_intelligence.layout.engine import VisualLayoutEngine
        from docagent.document_intelligence.classification.page_classifier import PageClassifier
        from docagent.document_intelligence.processors.router import IntelligentProcessorRouter

        parser = NativePDFParser()
        ep = parser.parse_pdf(pdf_path)
        page = next((p for p in ep.pages if p.page_number == page_number), None)
        if not page:
            return {"routing_decision": None, "error": "page not found"}

        layout_engine = VisualLayoutEngine()
        classifier = PageClassifier()
        router = IntelligentProcessorRouter()

        layout = layout_engine.analyze_page_layout(page, pdf_path=Path(pdf_path))
        understanding = classifier.classify_page(page, layout_result=layout)

        t0 = time.perf_counter()
        decision = router.decide_routing(understanding=understanding, layout=layout)
        dur_ms = (time.perf_counter() - t0) * 1000

        return {
            "case_type": decision.case_type,
            "primary_processor": decision.primary_processor.value,
            "secondary_processors": [p.value for p in decision.secondary_processors],
            "operations": [op.value for op in decision.operations],
            "routing_reason": decision.routing_reason,
            "escalation_policy": decision.escalation_policy,
            "estimated_memory_mb": decision.estimated_memory_mb,
            "routing_duration_ms": round(dur_ms, 3),
        }
    except Exception as e:
        return {"routing_decision": None, "error": str(e)}


# ---------------------------------------------------------------------------
# Main benchmark runner
# ---------------------------------------------------------------------------

def run_benchmark(pages: list[int], output_path: str) -> None:
    results: dict[str, Any] = {
        "benchmark_timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "hardware": "Apple M5, 16 GB unified memory",
        "documents": {},
    }

    for doc_id, doc_cfg in DOCUMENTS.items():
        pdf_path = doc_cfg["path"]
        if not Path(pdf_path).exists():
            print(f"  [SKIP] {doc_id}: file not found at {pdf_path}")
            continue

        print(f"\n{'='*60}")
        print(f"Document: {doc_cfg['label']}")
        print(f"Path: {pdf_path}")

        pages_to_run = pages if pages else doc_cfg["benchmark_pages"]
        doc_results: dict[str, Any] = {"label": doc_cfg["label"], "pages": {}}

        for page_number in pages_to_run:
            print(f"\n  Page {page_number}:")
            page_dims = _get_page_dims(pdf_path, page_number)
            print(f"    Dimensions: {page_dims[0]:.1f} x {page_dims[1]:.1f} pts")

            page_results: dict[str, Any] = {
                "page_dims_pts": page_dims,
                "processors": {},
            }

            # 1. Routing decision (very fast, always run)
            print("    [router] Deciding routing...", flush=True)
            routing = _measure_routing(pdf_path, page_number)
            page_results["routing_decision"] = routing
            print(f"    [router] Case: {routing.get('case_type', 'N/A')}")

            # 2. Native PDFium
            print("    [native] Measuring PDFium...", flush=True)
            native = _measure_native_pdfium(pdf_path, page_number)
            page_results["processors"]["native_pdfium"] = native
            print(f"    [native] {native.get('status')} — {native.get('duration_ms')} ms, "
                  f"blocks={native.get('blocks_detected')}, tables={native.get('tables_detected')}")

            # 3. Chandra availability check (no actual execution without vLLM)
            print("    [chandra] Checking availability...", flush=True)
            chandra = _measure_chandra(pdf_path, page_number)
            page_results["processors"]["chandra_ocr_2"] = chandra
            print(f"    [chandra] {chandra.get('status')}")

            # 4. Surya
            print("    [surya] Running layout + table recognition...", flush=True)
            surya = _measure_surya(pdf_path, page_number, page_dims)
            page_results["processors"]["surya"] = surya
            print(f"    [surya] {surya.get('status')} — {surya.get('duration_ms')} ms, "
                  f"regions={surya.get('layout_regions_detected')}, tables={surya.get('tables_detected')}")

            # 5. Marker
            print("    [marker] Running Marker PDF pipeline...", flush=True)
            marker = _measure_marker(pdf_path, page_number, page_dims)
            page_results["processors"]["marker"] = marker
            print(f"    [marker] {marker.get('status')} — {marker.get('duration_ms')} ms, "
                  f"blocks={marker.get('blocks_detected')}, md_chars={marker.get('markdown_chars')}")

            doc_results["pages"][str(page_number)] = page_results

        results["documents"][doc_id] = doc_results

    # Write output
    out_path = Path(output_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w") as f:
        json.dump(results, f, indent=2, default=str)

    print(f"\n\nBenchmark complete. Results written to: {out_path}")

    # Print summary table
    print("\n" + "="*80)
    print("BENCHMARK SUMMARY")
    print("="*80)
    print(f"{'Document':<30} {'Page':<6} {'Processor':<20} {'Status':<15} {'ms':<8} {'Mem MB':<10} {'Blocks':<8} {'Tables'}")
    print("-"*80)
    for doc_id, doc_data in results["documents"].items():
        for pg_num, pg_data in doc_data.get("pages", {}).items():
            for proc_name, proc_data in pg_data.get("processors", {}).items():
                print(
                    f"{doc_id[:30]:<30} {pg_num:<6} {proc_name:<20} "
                    f"{str(proc_data.get('status','?')):<15} "
                    f"{str(proc_data.get('duration_ms','N/A')):<8} "
                    f"{str(proc_data.get('peak_memory_mb','N/A')):<10} "
                    f"{str(proc_data.get('blocks_detected', proc_data.get('layout_regions_detected','N/A'))):<8} "
                    f"{str(proc_data.get('tables_detected','N/A'))}"
                )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="DocAgent Processor Benchmark")
    parser.add_argument("--pages", type=str, default="", help="Comma-separated page numbers (e.g. 1,12,13)")
    parser.add_argument(
        "--output",
        type=str,
        default="data/artifacts/processor_benchmark.json",
        help="Output JSON path",
    )
    args = parser.parse_args()

    pages = [int(p.strip()) for p in args.pages.split(",") if p.strip()] if args.pages else []
    run_benchmark(pages=pages, output_path=args.output)
