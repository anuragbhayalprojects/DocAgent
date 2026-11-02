"""Scorer Implementations for Document Intelligence Evaluation (Phase 2E).

Provides modular, deterministic scorers evaluating text accuracy, classification,
table reconstruction, structured value precision, and evidence reference integrity.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from docagent.evaluation.metrics import (
    calculate_cer,
    calculate_structured_value_accuracy,
    calculate_table_cell_accuracy,
    calculate_text_completeness,
    calculate_wer,
    validate_evidence_reference_format,
)
from docagent.evaluation.models import DatasetEntry, EvaluationMetricResult


class BaseScorer(ABC):
    """Abstract contract for domain-specific evaluation scoring."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Name of the scorer."""
        ...

    @property
    @abstractmethod
    def category(self) -> str:
        """Metric category."""
        ...

    @abstractmethod
    def score(self, entry: DatasetEntry, candidate: Any) -> list[EvaluationMetricResult]:
        """Score candidate output against dataset entry ground truth."""
        ...


class TextExtractionScorer(BaseScorer):
    """Scores candidate extracted text against ground truth for CER, WER, and completeness."""

    @property
    def name(self) -> str:
        return "text_extraction_scorer"

    @property
    def category(self) -> str:
        return "text"

    def score(self, entry: DatasetEntry, candidate: Any) -> list[EvaluationMetricResult]:
        gt_text = entry.ground_truth.full_text
        # Extract candidate text from string, CDO, ExtractedDocument, or dict
        cand_text = self._extract_text(candidate)

        cer_val, cer_score = calculate_cer(gt_text, cand_text)
        wer_val, wer_score = calculate_wer(gt_text, cand_text)
        completeness = calculate_text_completeness(gt_text, cand_text)

        return [
            EvaluationMetricResult(
                metric_name="character_error_rate",
                category=self.category,
                score=cer_score,
                raw_value=cer_val,
                interpretation=f"CER: {cer_val:.2%} (score: {cer_score:.2f})",
                details={"gt_chars": len(gt_text), "cand_chars": len(cand_text)},
            ),
            EvaluationMetricResult(
                metric_name="word_error_rate",
                category=self.category,
                score=wer_score,
                raw_value=wer_val,
                interpretation=f"WER: {wer_val:.2%} (score: {wer_score:.2f})",
                details={"gt_words": len(gt_text.split()), "cand_words": len(cand_text.split())},
            ),
            EvaluationMetricResult(
                metric_name="text_completeness",
                category=self.category,
                score=completeness,
                raw_value=completeness,
                interpretation=f"Token Completeness: {completeness:.2%}",
            ),
        ]

    def _extract_text(self, candidate: Any) -> str:
        if isinstance(candidate, str):
            return candidate
        if isinstance(candidate, dict):
            if "full_text" in candidate:
                return str(candidate["full_text"])
            if "text_blocks" in candidate:
                return " ".join(
                    b.get("text", "") for b in candidate["text_blocks"] if isinstance(b, dict)
                )
            if "pages" in candidate:
                return " ".join(
                    str(p.get("text", "")) for p in candidate["pages"] if isinstance(p, dict)
                )
        if hasattr(candidate, "full_text"):
            return str(candidate.full_text)
        if hasattr(candidate, "pages"):
            return " ".join(getattr(p, "text", "") for p in candidate.pages)
        return str(candidate or "")


class ClassificationScorer(BaseScorer):
    """Scores document classification accuracy against taxonomy ground truth."""

    @property
    def name(self) -> str:
        return "classification_scorer"

    @property
    def category(self) -> str:
        return "classification"

    def score(self, entry: DatasetEntry, candidate: Any) -> list[EvaluationMetricResult]:
        gt_class = entry.ground_truth.primary_classification
        cand_class = self._extract_classification(candidate)

        is_exact = gt_class.lower() == cand_class.lower()
        score = 1.0 if is_exact else 0.0

        # Partial credit check if taxonomy domain matches
        gt_domain = gt_class.split(".")[0]
        cand_domain = cand_class.split(".")[0]
        domain_match = gt_domain.lower() == cand_domain.lower()

        return [
            EvaluationMetricResult(
                metric_name="classification_accuracy",
                category=self.category,
                score=score,
                raw_value=1.0 if is_exact else 0.0,
                interpretation=f"Expected '{gt_class}', got '{cand_class}' (exact={is_exact})",
                details={
                    "ground_truth": gt_class,
                    "prediction": cand_class,
                    "domain_match": domain_match,
                },
            )
        ]

    def _extract_classification(self, candidate: Any) -> str:
        if isinstance(candidate, str):
            return candidate
        if isinstance(candidate, dict):
            if "primary_classification" in candidate:
                return str(candidate["primary_classification"])
            if "document_type" in candidate:
                return str(candidate["document_type"])
            if "classification" in candidate:
                c = candidate["classification"]
                if isinstance(c, dict) and "primary_label" in c:
                    return str(c["primary_label"].get("taxonomy_id", ""))
                return str(c)
        if hasattr(candidate, "primary_classification"):
            return str(candidate.primary_classification)
        if hasattr(candidate, "metadata") and hasattr(candidate.metadata, "document_type"):
            return str(candidate.metadata.document_type)
        if hasattr(candidate, "classification") and hasattr(
            candidate.classification, "primary_label"
        ):
            return str(candidate.classification.primary_label.taxonomy_id)
        return ""


class TableExtractionScorer(BaseScorer):
    """Scores table detection and cell reconstruction accuracy against ground truth."""

    @property
    def name(self) -> str:
        return "table_extraction_scorer"

    @property
    def category(self) -> str:
        return "table"

    def score(self, entry: DatasetEntry, candidate: Any) -> list[EvaluationMetricResult]:
        gt_tables = entry.ground_truth.tables
        cand_tables = self._extract_tables(candidate)

        # 1. Detection count score
        expected_count = len(gt_tables)
        detected_count = len(cand_tables)

        if expected_count == 0 and detected_count == 0:
            det_score = 1.0
        elif expected_count == 0 or detected_count == 0:
            det_score = 0.0
        else:
            det_score = min(detected_count, expected_count) / max(detected_count, expected_count)

        # 2. Cell accuracy for overlapping tables
        cell_accs = []
        for idx in range(min(expected_count, detected_count)):
            gt_t = gt_tables[idx]
            cand_t = cand_tables[idx]
            acc = calculate_table_cell_accuracy(gt_t.rows, cand_t.get("rows", []))
            cell_accs.append(acc)

        fallback = 1.0 if expected_count == 0 else 0.0
        avg_cell_acc = sum(cell_accs) / len(cell_accs) if cell_accs else fallback

        return [
            EvaluationMetricResult(
                metric_name="table_detection_score",
                category=self.category,
                score=det_score,
                raw_value=float(detected_count),
                interpretation=f"Detected {detected_count}/{expected_count} tables",
                details={"expected": expected_count, "detected": detected_count},
            ),
            EvaluationMetricResult(
                metric_name="table_cell_accuracy",
                category=self.category,
                score=avg_cell_acc,
                raw_value=avg_cell_acc,
                interpretation=f"Cell Accuracy: {avg_cell_acc:.2%}",
                details={"table_scores": cell_accs},
            ),
        ]

    def _extract_tables(self, candidate: Any) -> list[dict[str, Any]]:
        if isinstance(candidate, dict) and "tables" in candidate:
            raw_tbls = candidate["tables"]
            return [t for t in raw_tbls if isinstance(t, dict)]
        if hasattr(candidate, "tables"):
            res = []
            for t in candidate.tables:
                if hasattr(t, "rows"):
                    res.append({"headers": getattr(t, "headers", []), "rows": t.rows})
                elif hasattr(t, "cells"):
                    # Reconstruct table grid from CDOTable or ExtractedTable cells
                    headers = list(getattr(t, "headers", []))
                    cells = getattr(t, "cells", [])
                    if cells:
                        row_dict: dict[int, dict[int, str]] = {}
                        row_is_header: dict[int, bool] = {}
                        for c in cells:
                            is_dict = isinstance(c, dict)
                            r_idx = c.get("row_index", 0) if is_dict else getattr(c, "row_index", 0)
                            c_idx = c.get("col_index", 0) if is_dict else getattr(c, "col_index", 0)
                            txt = c.get("text", "") if is_dict else getattr(c, "text", "")
                            is_hdr = (
                                c.get("is_header", False)
                                if is_dict
                                else getattr(c, "is_header", False)
                            )
                            row_dict.setdefault(r_idx, {})[c_idx] = str(txt)
                            if r_idx not in row_is_header:
                                row_is_header[r_idx] = is_hdr
                            else:
                                row_is_header[r_idx] = row_is_header[r_idx] and is_hdr

                        sorted_row_indices = sorted(row_dict.keys())
                        reconstructed_rows: list[list[str]] = []
                        for r_idx in sorted_row_indices:
                            cols = row_dict[r_idx]
                            max_c = max(cols.keys()) if cols else -1
                            row_cells = [cols.get(ci, "") for ci in range(max_c + 1)]
                            if row_is_header.get(r_idx, False) and len(sorted_row_indices) > 1:
                                if not headers:
                                    headers = row_cells
                            else:
                                reconstructed_rows.append(row_cells)

                        res.append({"headers": headers, "rows": reconstructed_rows})
                    else:
                        res.append({"headers": headers, "rows": []})
            return res
        return []


class StructuredValueScorer(BaseScorer):
    """Scores structured extracted values and financial normalization against ground truth."""

    @property
    def name(self) -> str:
        return "structured_value_scorer"

    @property
    def category(self) -> str:
        return "structured"

    def score(self, entry: DatasetEntry, candidate: Any) -> list[EvaluationMetricResult]:
        gt_values = [v.model_dump() for v in entry.ground_truth.values]
        cand_values = self._extract_values(candidate)

        prec, rec, f1 = calculate_structured_value_accuracy(gt_values, cand_values)

        return [
            EvaluationMetricResult(
                metric_name="value_extraction_precision",
                category=self.category,
                score=prec,
                raw_value=prec,
                interpretation=f"Value Precision: {prec:.2%}",
            ),
            EvaluationMetricResult(
                metric_name="value_extraction_recall",
                category=self.category,
                score=rec,
                raw_value=rec,
                interpretation=f"Value Recall: {rec:.2%}",
            ),
            EvaluationMetricResult(
                metric_name="value_extraction_f1",
                category=self.category,
                score=f1,
                raw_value=f1,
                interpretation=f"Value F1 Score: {f1:.2%}",
                details={"ground_truth_count": len(gt_values), "candidate_count": len(cand_values)},
            ),
        ]

    def _extract_values(self, candidate: Any) -> list[dict[str, Any]]:
        if isinstance(candidate, dict):
            if "values" in candidate and isinstance(candidate["values"], list):
                return [v for v in candidate["values"] if isinstance(v, dict)]
            if "extracted_values" in candidate and isinstance(candidate["extracted_values"], list):
                return [v for v in candidate["extracted_values"] if isinstance(v, dict)]
            return []
        if hasattr(candidate, "values"):
            res = []
            vals = candidate.values
            if isinstance(vals, (list, tuple)):
                for v in vals:
                    if hasattr(v, "model_dump"):
                        res.append(v.model_dump())
                    elif isinstance(v, dict):
                        res.append(v)
            return res
        if hasattr(candidate, "extracted_values"):
            res = []
            vals = candidate.extracted_values
            if isinstance(vals, (list, tuple)):
                for v in vals:
                    if hasattr(v, "model_dump"):
                        res.append(v.model_dump())
                    elif isinstance(v, dict):
                        res.append(v)
            return res
        return []


class EvidenceIntegrityScorer(BaseScorer):
    """Verifies evidence reference syntax and page bounds conformance (ADR-0013)."""

    @property
    def name(self) -> str:
        return "evidence_integrity_scorer"

    @property
    def category(self) -> str:
        return "evidence"

    def score(self, entry: DatasetEntry, candidate: Any) -> list[EvaluationMetricResult]:
        refs = self._extract_evidence_refs(candidate)

        if not refs:
            # If no citations produced, score 1.0 if ground truth has no citations, else 0.0
            score = 1.0 if not entry.ground_truth.evidence_refs else 0.0
            exp_count = len(entry.ground_truth.evidence_refs)
            return [
                EvaluationMetricResult(
                    metric_name="evidence_reference_validity",
                    category=self.category,
                    score=score,
                    raw_value=0.0,
                    interpretation=f"Found 0 evidence references (expected {exp_count})",
                )
            ]

        valid_count = sum(1 for r in refs if validate_evidence_reference_format(r))
        valid_ratio = valid_count / len(refs)
        return [
            EvaluationMetricResult(
                metric_name="evidence_reference_validity",
                category=self.category,
                score=valid_ratio,
                raw_value=valid_ratio,
                interpretation=f"Evidence Validity: {valid_count}/{len(refs)} ({valid_ratio:.2%})",
                details={"total_references": len(refs), "valid_references": valid_count},
            )
        ]

    def _extract_evidence_refs(self, candidate: Any) -> list[str]:
        refs: list[str] = []
        if isinstance(candidate, dict):
            if "evidence_refs" in candidate:
                refs.extend(str(r) for r in candidate["evidence_refs"])
            if "citations" in candidate:
                for c in candidate["citations"]:
                    if isinstance(c, dict) and "evidence_ref" in c:
                        refs.append(str(c["evidence_ref"]))
            for key in ("tables", "values", "entities", "figures"):
                if key in candidate and isinstance(candidate[key], list):
                    for item in candidate[key]:
                        if isinstance(item, dict) and item.get("evidence_ref"):
                            refs.append(str(item["evidence_ref"]))
            if "structure" in candidate and isinstance(candidate["structure"], dict):
                st = candidate["structure"]
                for subkey in ("sections", "headings", "clauses"):
                    if subkey in st and isinstance(st[subkey], list):
                        for el in st[subkey]:
                            if isinstance(el, dict) and el.get("evidence_ref"):
                                refs.append(str(el["evidence_ref"]))
        else:
            if hasattr(candidate, "citations"):
                for c in candidate.citations:
                    ref = getattr(c, "evidence_ref", None)
                    if ref:
                        refs.append(str(ref))
            if hasattr(candidate, "evidence_refs"):
                refs.extend([str(r) for r in candidate.evidence_refs])
            for attr in ("tables", "values", "extracted_values", "entities", "figures"):
                if hasattr(candidate, attr):
                    val = getattr(candidate, attr)
                    if isinstance(val, (list, tuple)):
                        for item in val:
                            ref = getattr(item, "evidence_ref", None)
                            if ref:
                                refs.append(str(ref))
            if hasattr(candidate, "structure") and candidate.structure is not None:
                st = candidate.structure
                for sub_attr in ("sections", "headings", "clauses"):
                    if hasattr(st, sub_attr):
                        val = getattr(st, sub_attr)
                        if isinstance(val, (list, tuple)):
                            for el in val:
                                ref = getattr(el, "evidence_ref", None)
                                if ref:
                                    refs.append(str(ref))
        return refs


class CompositeScorer:
    """Aggregates multiple domain scorers into an overall evaluation score."""

    DEFAULT_WEIGHTS = {
        "text": 0.20,
        "classification": 0.20,
        "table": 0.25,
        "structured": 0.25,
        "evidence": 0.10,
    }

    def __init__(
        self,
        scorers: list[BaseScorer] | None = None,
        weights: dict[str, float] | None = None,
    ) -> None:
        self.scorers = scorers or [
            TextExtractionScorer(),
            ClassificationScorer(),
            TableExtractionScorer(),
            StructuredValueScorer(),
            EvidenceIntegrityScorer(),
        ]
        self.weights = weights or dict(self.DEFAULT_WEIGHTS)

    def score_entry(self, entry: DatasetEntry, candidate: Any) -> list[EvaluationMetricResult]:
        """Compute all metric results for a single dataset entry."""
        results: list[EvaluationMetricResult] = []
        for scorer in self.scorers:
            results.extend(scorer.score(entry, candidate))
        return results

    def compute_overall_score(self, results: list[EvaluationMetricResult]) -> float:
        """Compute weighted overall score from a list of metric results."""
        if not results:
            return 0.0

        category_scores: dict[str, list[float]] = {}
        for r in results:
            category_scores.setdefault(r.category, []).append(r.score)

        weighted_sum = 0.0
        total_weight = 0.0

        for cat, scores in category_scores.items():
            avg_cat_score = sum(scores) / len(scores)
            w = self.weights.get(cat, 0.10)
            weighted_sum += avg_cat_score * w
            total_weight += w

        if total_weight <= 0.0:
            return sum(r.score for r in results) / len(results)

        return min(1.0, max(0.0, weighted_sum / total_weight))
