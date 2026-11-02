"""Evidence Integrity Scope and Boundary Verification (Phase 2E Condition F).

Formally defines and verifies the exact technical scope of EvidenceIntegrityScorer:
1. Scope Included:
   - Deterministic regex syntax validation per ADR-0013 ('page:<N>#<anchor>' or 'page:<N>')
   - Page bound enforcement (page >= 1)
   - Multi-tier recursive extraction across candidate dictionaries and objects
   - Valid vs malformed ratio computation
2. Scope Excluded (Architectural Boundaries):
   - Anchor existence resolution (verifying target anchor ID exists in layout blocks)
   - Semantic claim verification (natural language inference, factuality, entailment)
"""

from __future__ import annotations

from typing import Any

import pytest

from docagent.evaluation.metrics import validate_evidence_reference_format
from docagent.evaluation.models import DatasetEntry, GroundTruth
from docagent.evaluation.scorers import EvidenceIntegrityScorer


def _make_dummy_entry(expected_refs: list[str] | None = None) -> DatasetEntry:
    """Helper to construct minimal DatasetEntry with specified ground truth references."""
    return DatasetEntry(
        entry_id="doc_test_evidence",
        filename="test_doc.pdf",
        file_path="data/raw/test_doc.pdf",
        file_hash="hash_evidence_test",
        category="financial",
        modality="digital",
        ground_truth=GroundTruth(
            document_id="doc_test_evidence",
            page_count=2,
            modality="digital",
            primary_classification="financial.annual_report",
            full_text="Sample text for testing",
            evidence_refs=expected_refs
            if expected_refs is not None
            else ["page:1#tbl_01", "page:2#sec_01"],
        ),
    )


# =============================================================================
# 1. Regex Syntax Validation and Page Bound Checks
# =============================================================================


@pytest.mark.parametrize(
    ("ref", "expected"),
    [
        ("page:1#tbl_01", True),
        ("page:2", True),
        ("page:10#block-5", True),
        ("page:3#date.0", True),
        ("page:1#heading_title", True),
        ("page:99#appendix_a_part1", True),
        # Invalid references:
        ("invalid", False),
        ("page:0#tbl", False),  # Page must be >= 1
        ("page:0", False),
        ("page:-1", False),
        ("page:-5#tbl", False),
        ("p:1#tbl", False),
        ("page:abc", False),
        ("", False),
        (None, False),
        ("page:1#", False),  # Empty anchor string after hash
        ("section:1#tbl", False),
    ],
)
def test_evidence_reference_format_syntax_validation(ref: Any, expected: bool) -> None:
    """Verify ADR-0013 regex syntax rules and positive page number enforcement."""
    assert validate_evidence_reference_format(ref) is expected


# =============================================================================
# 2. Multi-tier Extraction from Dicts, Lists, and Nested Objects
# =============================================================================


def test_evidence_integrity_scorer_candidate_extraction_sources() -> None:
    """Verify extraction of evidence references from all supported candidate fields."""
    scorer = EvidenceIntegrityScorer()
    entry = _make_dummy_entry(["page:1#tbl_01"])

    # 1. Flat list in candidate dict
    cand_flat = {"evidence_refs": ["page:1#tbl_01", "page:2#fig_02"]}
    results_flat = scorer.score(entry, cand_flat)
    assert len(results_flat) == 1
    assert results_flat[0].score == 1.0

    # 2. Nested across tables, values, entities, citations, and structure
    cand_nested = {
        "citations": [{"evidence_ref": "page:1#cite_1"}],
        "tables": [{"table_id": "t1", "evidence_ref": "page:1#tbl_1"}],
        "values": [{"val": 100, "evidence_ref": "page:2#val_1"}],
        "entities": [{"name": "Acme", "evidence_ref": "page:1#ent_1"}],
        "figures": [{"fig_id": "f1", "evidence_ref": "page:2#fig_1"}],
        "structure": {
            "sections": [{"title": "Sec1", "evidence_ref": "page:1#sec_1"}],
            "headings": [{"title": "H1", "evidence_ref": "page:1#h_1"}],
        },
    }
    results_nested = scorer.score(entry, cand_nested)
    assert results_nested[0].score == 1.0
    assert results_nested[0].details["total_references"] == 7
    assert results_nested[0].details["valid_references"] == 7


# =============================================================================
# 3. Ratio Scoring: Partial, Zero, and Fallback Behaviors
# =============================================================================


def test_evidence_integrity_scorer_ratio_scoring() -> None:
    """Verify valid-to-total ratio score computation and missing reference handling."""
    scorer = EvidenceIntegrityScorer()

    # 1. Mixed valid and malformed references (50% ratio)
    entry = _make_dummy_entry()
    cand_mixed = {
        "evidence_refs": ["page:1#tbl_01", "malformed_ref", "page:2#sec_01", "page:0#bad"]
    }
    results = scorer.score(entry, cand_mixed)
    assert results[0].score == 0.50
    assert results[0].details["total_references"] == 4
    assert results[0].details["valid_references"] == 2

    # 2. Candidate produced zero references when ground truth expected them
    cand_empty: dict[str, Any] = {"evidence_refs": []}
    res_empty = scorer.score(entry, cand_empty)
    assert res_empty[0].score == 0.0

    # 3. Candidate produced zero references and ground truth also expects 0
    entry_none = _make_dummy_entry(expected_refs=[])
    res_none = scorer.score(entry_none, cand_empty)
    assert res_none[0].score == 1.0


# =============================================================================
# 4. Scope Boundary Verification (Anchor Resolution & Semantic Non-Verification)
# =============================================================================


def test_evidence_integrity_scorer_scope_boundaries() -> None:
    """Document and verify technical boundaries of EvidenceIntegrityScorer.

    Boundary Clarifications:
    1. Reference Format Only: Scorer inspects syntax against ADR-0013 and page >= 1.
    2. No Anchor Existence Resolution: Syntactically valid references like
       'page:1#nonexistent_anchor' receive a score of 1.0 because the scorer does not
       parse the underlying PDF block IDs.
    3. No Semantic NLI Claim Verification: A reference pointing to a completely hallucinated or
       contradictory value (e.g. claiming revenue was 999 Trillion grounded by 'page:1#rev_01')
       still passes validation, because semantic entailment is out of scope.
    """
    scorer = EvidenceIntegrityScorer()
    entry = _make_dummy_entry()

    # Reference with completely fictitious anchor ID passes syntax check
    cand_fictitious_anchor = {
        "values": [
            {
                "raw_text": "₹ 999,999,999,999.00",  # Wildly false claim
                "normalized_value": 999999999999.0,
                "evidence_ref": "page:1#fictitious_anchor_not_in_document",
            }
        ]
    }
    results = scorer.score(entry, cand_fictitious_anchor)

    # Scorer intentionally passes this with 1.0: it is a syntax & format validator,
    # NOT an NLI semantic claim verifier
    assert results[0].score == 1.0
    assert results[0].details["valid_references"] == 1
    assert results[0].metric_name == "evidence_reference_validity"
