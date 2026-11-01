"""Unit tests for CDO Document Transformation Layer (Phase 2D)."""

import pytest
from tests.unit.test_cdo_models import create_sample_cdo

from docagent.document_intelligence.canonical_document.models import CanonicalDocumentObject
from docagent.document_intelligence.transformation.models import (
    TransformationTarget,
    TransformedDocument,
)
from docagent.document_intelligence.transformation.transformer import CDOTransformer


@pytest.fixture
def sample_cdo() -> CanonicalDocumentObject:
    return create_sample_cdo()


@pytest.fixture
def transformer() -> CDOTransformer:
    return CDOTransformer()


def test_transform_structured_json(
    sample_cdo: CanonicalDocumentObject, transformer: CDOTransformer
) -> None:
    res = transformer.transform(sample_cdo, TransformationTarget.STRUCTURED_JSON)

    assert isinstance(res, TransformedDocument)
    assert res.target_format == TransformationTarget.STRUCTURED_JSON
    assert res.content_json is not None
    assert "identity" in res.content_json
    assert "classification" in res.content_json
    assert "structure" in res.content_json
    assert res.document_id == sample_cdo.document_id
    assert res.source_hash == sample_cdo.identity.content_hash
    assert len(res.tables) == len(sample_cdo.tables)
    assert len(res.findings) > 0
    assert len(res.evidence_links) > 0


def test_transform_markdown(
    sample_cdo: CanonicalDocumentObject, transformer: CDOTransformer
) -> None:
    res = transformer.transform(sample_cdo, TransformationTarget.MARKDOWN)

    assert isinstance(res, TransformedDocument)
    assert res.target_format == TransformationTarget.MARKDOWN
    assert res.content_text is not None
    assert f"# {sample_cdo.metadata.title}" in res.content_text
    assert sample_cdo.document_id in res.content_text
    assert "## Table of Contents & Structure" in res.content_text
    assert "## Tabular Data" in res.content_text
    assert "## Key Findings & Extracted Observations" in res.content_text


def test_transform_normalized_tables(
    sample_cdo: CanonicalDocumentObject, transformer: CDOTransformer
) -> None:
    res = transformer.transform(sample_cdo, TransformationTarget.NORMALIZED_TABLES)

    assert isinstance(res, TransformedDocument)
    assert res.target_format == TransformationTarget.NORMALIZED_TABLES
    assert len(res.tables) == len(sample_cdo.tables)
    assert res.content_json is not None
    assert "tables" in res.content_json

    tbl = res.tables[0]
    assert tbl.table_id == sample_cdo.tables[0].table_id
    assert len(tbl.headers) > 0
    assert len(tbl.rows) > 0
    # Verify numeric values extracted
    assert len(tbl.numeric_values) > 0


def test_transform_structured_findings(
    sample_cdo: CanonicalDocumentObject, transformer: CDOTransformer
) -> None:
    res = transformer.transform(sample_cdo, TransformationTarget.STRUCTURED_FINDINGS)

    assert isinstance(res, TransformedDocument)
    assert res.target_format == TransformationTarget.STRUCTURED_FINDINGS
    assert len(res.findings) > 0
    assert res.content_json is not None
    assert "findings" in res.content_json

    # Check finding attributes
    f0 = res.findings[0]
    assert f0.finding_id.startswith("fnd_")
    assert len(f0.evidence_refs) > 0
    assert f0.raw_source_value is not None


def test_transform_evidence_linked(
    sample_cdo: CanonicalDocumentObject, transformer: CDOTransformer
) -> None:
    res = transformer.transform(sample_cdo, TransformationTarget.EVIDENCE_LINKED_CONTENT)

    assert isinstance(res, TransformedDocument)
    assert res.target_format == TransformationTarget.EVIDENCE_LINKED_CONTENT
    assert res.content_text is not None
    assert "Evidence Map" in res.content_text
    assert len(res.evidence_links) > 0

    link0 = res.evidence_links[0]
    assert link0.link_id.startswith("lnk_")
    assert link0.page_number >= 1
    assert link0.evidence_ref != ""


def test_transform_string_target(
    sample_cdo: CanonicalDocumentObject, transformer: CDOTransformer
) -> None:
    res = transformer.transform(sample_cdo, "markdown")
    assert res.target_format == TransformationTarget.MARKDOWN


def test_transform_invalid_target(
    sample_cdo: CanonicalDocumentObject, transformer: CDOTransformer
) -> None:
    with pytest.raises(ValueError):
        transformer.transform(sample_cdo, "unsupported_format")


def test_numeric_parsing_in_table(transformer: CDOTransformer) -> None:
    assert transformer._parse_cell_numeric("$1,234.56") == 1234.56
    assert transformer._parse_cell_numeric("€ 999.00") == 999.00
    assert transformer._parse_cell_numeric("Rs. 50,000") == 50000.0
    assert transformer._parse_cell_numeric("(450.25)") == -450.25
    assert transformer._parse_cell_numeric("15.5%") == 15.5
    assert transformer._parse_cell_numeric("Not a number") is None
    assert transformer._parse_cell_numeric("") is None
