"""Unit Tests for Extensible Document Taxonomy (Phase 2C)."""

import tempfile
from pathlib import Path

from docagent.document_intelligence.classification.taxonomy import (
    DEFAULT_TAXONOMY_PATH,
    TaxonomyManager,
)


def test_taxonomy_loading_default() -> None:
    """Verify default taxonomy YAML loads successfully with expected core domains."""
    tm = TaxonomyManager(DEFAULT_TAXONOMY_PATH)
    assert tm.version == "2.0.0"

    domains = tm.list_domains()
    assert "financial" in domains
    assert "legal" in domains
    assert "accounting" in domains
    assert "corporate"
    assert "regulatory" in domains
    assert "general" in domains

    # Verify specific types exist
    annual_rep = tm.get_type("annual_report")
    assert annual_rep is not None
    assert annual_rep.domain == "financial"
    assert annual_rep.composite_id == "financial.annual_report"
    assert "integrated report" in annual_rep.aliases
    assert "10-k" in annual_rep.aliases


def test_taxonomy_composite_lookup() -> None:
    """Verify lookup by composite ID (domain.type) and short ID."""
    tm = TaxonomyManager()
    node_comp = tm.get_type("legal.contract")
    node_short = tm.get_type("contract")

    assert node_comp is not None
    assert node_short is not None
    assert node_comp.id == "contract"
    assert node_short.composite_id == "legal.contract"


def test_taxonomy_label_validation() -> None:
    """Verify taxonomy label validation rules."""
    tm = TaxonomyManager()
    assert tm.validate_label("financial", "annual_report")
    assert tm.validate_label("financial", "annual_report", subtype="statutory_annual_report")
    # Non-existent domain
    assert not tm.validate_label("non_existent_domain", "annual_report")
    # Non-existent type
    assert not tm.validate_label("financial", "non_existent_type")
    # Invalid subtype
    assert not tm.validate_label("financial", "annual_report", subtype="invalid_subtype_xyz")


def test_dynamic_taxonomy_extension() -> None:
    """Verify registering a new document type dynamically at runtime without code changes."""
    tm = TaxonomyManager()

    new_node = tm.register_type(
        domain_id="environmental",
        type_id="carbon_audit_report",
        name="Carbon Audit Report",
        subtypes=["scope_1_2_report", "scope_3_verification"],
        aliases=["carbon credits", "ghg emission audit", "esg carbon report"],
        typical_segments=["executive_summary", "emissions_ledger", "offset_certifications"],
        confidence_threshold=0.65,
    )

    assert new_node.composite_id == "environmental.carbon_audit_report"
    assert tm.get_type("environmental.carbon_audit_report") is not None
    assert tm.get_type("carbon_audit_report") is not None
    assert tm.validate_label("environmental", "carbon_audit_report", "scope_1_2_report")

    # Verify alias matching on new node
    matched = tm.match_text_aliases("This document is a formal GHG emission audit for 2026.")
    assert len(matched) >= 1
    top_node, top_score = matched[0]
    assert top_node.id == "carbon_audit_report"
    assert top_score >= 0.60


def test_match_text_aliases_ranking() -> None:
    """Verify alias scoring ranks most relevant document types highest."""
    tm = TaxonomyManager()

    # Financial text
    fin_text = (
        "Integrated Annual Report and statutory financial statements for fiscal year 2024. "
        "Director report and management discussion and analysis."
    )
    matches = tm.match_text_aliases(fin_text)
    assert len(matches) > 0
    top_node, score = matches[0]
    assert top_node.id == "annual_report"
    assert score > 0.60

    # Legal text
    legal_text = (
        "This Shareholders Agreement (SHA) is entered into between the Investor and the Promoters. "
        "Governing transfer restrictions, tag-along rights, and drag-along covenants."
    )
    legal_matches = tm.match_text_aliases(legal_text)
    assert len(legal_matches) > 0
    top_legal, l_score = legal_matches[0]
    assert top_legal.id == "shareholders_agreement"
    assert l_score > 0.60


def test_empty_or_missing_taxonomy_file() -> None:
    """Verify graceful handling when taxonomy configuration file does not exist."""
    with tempfile.TemporaryDirectory() as td:
        non_existent = Path(td) / "missing_tax.yaml"
        tm = TaxonomyManager(non_existent)
        assert tm.list_domains() == []
        assert tm.get_type("any") is None
        assert tm.match_text_aliases("some text") == []
