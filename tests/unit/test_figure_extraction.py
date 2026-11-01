"""Unit tests for Figure and Image Extraction Engine (Phase 2B)."""

import hashlib
from pathlib import Path

from tests.fixtures.pdf_builder import (
    create_minimal_digital_pdf,
    create_minimal_mixed_pdf,
)

from docagent.document_intelligence.extraction.models import (
    BoundingBox,
    FigureType,
)
from docagent.document_intelligence.figures.extractor import FigureExtractor


def test_save_figure_bytes_content_addressed(tmp_path: Path) -> None:
    """Verify figure bytes are saved to sharded content-addressed storage atomically."""
    artifacts_dir = tmp_path / "artifacts" / "figures"
    extractor = FigureExtractor(artifacts_dir=artifacts_dir)

    raw_bytes = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDRtest_image_bytes_docagent"
    expected_hash = hashlib.sha256(raw_bytes).hexdigest()

    bbox = BoundingBox(l=100.0, b=200.0, r=300.0, t=400.0)
    figure = extractor.save_figure_bytes(
        image_bytes=raw_bytes,
        page_number=1,
        bbox=bbox,
        image_format="png",
        caption="Sample figure",
    )

    assert figure.content_hash == expected_hash
    assert figure.figure_type == FigureType.IMAGE
    assert figure.caption == "Sample figure"
    assert figure.artifact_path is not None

    artifact_file = Path(figure.artifact_path)
    assert artifact_file.exists()
    assert artifact_file.read_bytes() == raw_bytes

    # Verify 2-character shard directory prefix: data/artifacts/figures/ab/abcdef...
    shard_dir_name = artifact_file.parent.name
    assert shard_dir_name == expected_hash[:2]

    # Test deduplication: saving identical bytes reuses existing artifact
    figure2 = extractor.save_figure_bytes(
        image_bytes=raw_bytes,
        page_number=2,
        bbox=bbox,
    )
    assert figure2.content_hash == expected_hash
    assert figure2.artifact_path == figure.artifact_path


def test_extract_figures_zero_images(tmp_path: Path) -> None:
    """Verify documents with zero images cleanly return empty figures list."""
    pdf_path = tmp_path / "digital.pdf"
    create_minimal_digital_pdf(pdf_path)

    extractor = FigureExtractor(artifacts_dir=tmp_path / "figures")
    figures = extractor.extract_figures_from_pdf_page(pdf_path, page_number=1)

    assert len(figures) == 0


def test_extract_figures_from_mixed_pdf(tmp_path: Path) -> None:
    """Verify embedded image figure extraction from mixed PDF."""
    pdf_path = tmp_path / "mixed.pdf"
    create_minimal_mixed_pdf(pdf_path)

    extractor = FigureExtractor(artifacts_dir=tmp_path / "figures")
    # Page 1 is digital text, zero images
    p1_figs = extractor.extract_figures_from_pdf_page(pdf_path, page_number=1)
    assert len(p1_figs) == 0

    # Page 2 has an embedded image
    p2_figs = extractor.extract_figures_from_pdf_page(pdf_path, page_number=2)
    assert len(p2_figs) >= 1
    fig = p2_figs[0]
    assert fig.page_number == 2
    assert fig.figure_type == FigureType.IMAGE
    assert fig.bbox.width > 0
    assert fig.bbox.height > 0
