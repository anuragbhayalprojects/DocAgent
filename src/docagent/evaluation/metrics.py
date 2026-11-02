"""Deterministic Metric Calculation Functions for Document Intelligence (Phase 2E).

Provides mathematical implementations for:
- Text Error Rates: CER, WER, and completeness
- Classification: Accuracy, Precision, Recall, Macro F1, and Confusion Matrix
- Table Extraction: Detection Precision/Recall and Cell Accuracy
- Structured Extraction: Field F1 and Numeric Value Normalization Accuracy
- Evidence Grounding: Syntax and Bounds Integrity
"""

from __future__ import annotations

import math
import re
from typing import Any

from docagent.evaluation.models import ConfusionMatrix


def levenshtein_distance(s1: str | list[str], s2: str | list[str]) -> int:
    """Compute Wagner-Fischer minimum edit distance between two sequences."""
    if s1 == s2:
        return 0
    if len(s1) == 0:
        return len(s2)
    if len(s2) == 0:
        return len(s1)

    previous_row = list(range(len(s2) + 1))
    for i, c1 in enumerate(s1):
        current_row = [i + 1]
        for j, c2 in enumerate(s2):
            insertions = previous_row[j + 1] + 1
            deletions = current_row[j] + 1
            substitutions = previous_row[j] + (c1 != c2)
            current_row.append(min(insertions, deletions, substitutions))
        previous_row = current_row

    return previous_row[-1]


def calculate_cer(reference: str, hypothesis: str) -> tuple[float, float]:
    """Calculate Character Error Rate (CER).

    Returns:
        tuple[cer_rate, normalized_score] where cer_rate >= 0.0 and score in [0.0, 1.0].
    """
    ref_clean = reference.strip()
    hyp_clean = hypothesis.strip()
    if not ref_clean and not hyp_clean:
        return 0.0, 1.0
    if not ref_clean:
        return 1.0, 0.0

    dist = levenshtein_distance(ref_clean, hyp_clean)
    cer = dist / max(len(ref_clean), 1)
    score = max(0.0, min(1.0, 1.0 - cer))
    return cer, score


def calculate_wer(reference: str, hypothesis: str) -> tuple[float, float]:
    """Calculate Word Error Rate (WER) using whitespace-delimited tokens.

    Returns:
        tuple[wer_rate, normalized_score] where wer_rate >= 0.0 and score in [0.0, 1.0].
    """
    ref_tokens = reference.strip().split()
    hyp_tokens = hypothesis.strip().split()
    if not ref_tokens and not hyp_tokens:
        return 0.0, 1.0
    if not ref_tokens:
        return 1.0, 0.0

    dist = levenshtein_distance(ref_tokens, hyp_tokens)
    wer = dist / max(len(ref_tokens), 1)
    score = max(0.0, min(1.0, 1.0 - wer))
    return wer, score


def calculate_text_completeness(reference: str, hypothesis: str) -> float:
    """Measure the proportion of reference tokens found in candidate text."""
    ref_tokens = set(re.findall(r"\b\w+\b", reference.lower()))
    if not ref_tokens:
        return 1.0
    hyp_tokens = set(re.findall(r"\b\w+\b", hypothesis.lower()))
    found = ref_tokens.intersection(hyp_tokens)
    return len(found) / len(ref_tokens)


def calculate_classification_metrics(
    references: list[str],
    hypotheses: list[str],
) -> tuple[float, float, float, float, ConfusionMatrix]:
    """Compute Accuracy, Precision, Recall, Macro F1, and Confusion Matrix.

    Returns:
        tuple[accuracy, macro_precision, macro_recall, macro_f1, confusion_matrix]
    """
    if len(references) != len(hypotheses) or not references:
        empty_matrix = ConfusionMatrix(labels=[], matrix=[])
        return 0.0, 0.0, 0.0, 0.0, empty_matrix

    labels = sorted(set(references).union(set(hypotheses)))
    label_to_idx = {lbl: idx for idx, lbl in enumerate(labels)}
    n = len(labels)
    matrix = [[0] * n for _ in range(n)]

    correct = 0
    for ref, hyp in zip(references, hypotheses, strict=False):
        r_idx = label_to_idx[ref]
        h_idx = label_to_idx[hyp]
        matrix[r_idx][h_idx] += 1
        if ref == hyp:
            correct += 1

    accuracy = correct / len(references)

    precision_per_class: dict[str, float] = {}
    recall_per_class: dict[str, float] = {}
    f1_per_class: dict[str, float] = {}

    for idx, lbl in enumerate(labels):
        tp = matrix[idx][idx]
        fp = sum(matrix[r][idx] for r in range(n) if r != idx)
        fn = sum(matrix[idx][c] for c in range(n) if c != idx)

        prec = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        rec = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = (2 * prec * rec) / (prec + rec) if (prec + rec) > 0 else 0.0

        precision_per_class[lbl] = prec
        recall_per_class[lbl] = rec
        f1_per_class[lbl] = f1

    macro_precision = sum(precision_per_class.values()) / max(n, 1)
    macro_recall = sum(recall_per_class.values()) / max(n, 1)
    macro_f1 = sum(f1_per_class.values()) / max(n, 1)

    cm = ConfusionMatrix(
        labels=labels,
        matrix=matrix,
        precision_per_class=precision_per_class,
        recall_per_class=recall_per_class,
        f1_per_class=f1_per_class,
    )

    return accuracy, macro_precision, macro_recall, macro_f1, cm


def calculate_table_cell_accuracy(
    ref_rows: list[list[Any]],
    hyp_rows: list[list[Any]],
) -> float:
    """Measure exact and numeric-normalized matching accuracy across tabular cells.

    Penalizes both missed reference cells and spurious/hallucinated candidate cells.
    """
    if not ref_rows and not hyp_rows:
        return 1.0
    if not ref_rows or not hyp_rows:
        return 0.0

    total_ref_cells = sum(len(r) for r in ref_rows)
    total_hyp_cells = sum(len(r) for r in hyp_rows)
    denominator = max(total_ref_cells, total_hyp_cells)
    if denominator == 0:
        return 1.0

    matched = 0
    for r_idx in range(min(len(ref_rows), len(hyp_rows))):
        ref_r = ref_rows[r_idx]
        hyp_r = hyp_rows[r_idx]
        for c_idx in range(min(len(ref_r), len(hyp_r))):
            val_r = ref_r[c_idx]
            val_h = hyp_r[c_idx]
            if _cells_match(val_r, val_h):
                matched += 1

    return matched / denominator


def _cells_match(val1: Any, val2: Any) -> bool:
    """Check if two cell values match as exact strings or normalized numbers."""
    if val1 == val2:
        return True
    s1 = str(val1).strip().replace(",", "")
    s2 = str(val2).strip().replace(",", "")
    if s1.lower() == s2.lower():
        return True
    # Try numeric equality
    try:
        n1 = float(s1.replace("₹", "").replace("$", "").replace("(", "-").replace(")", ""))
        n2 = float(s2.replace("₹", "").replace("$", "").replace("(", "-").replace(")", ""))
        return math.isclose(n1, n2, rel_tol=1e-4, abs_tol=1e-4)
    except ValueError:
        return False


def _raw_texts_match(s1: str, s2: str) -> bool:
    """Compare raw extracted text using normalized token sequences."""
    if not s1 or not s2:
        return False
    tokens1 = re.findall(r"\w+", s1.lower())
    tokens2 = re.findall(r"\w+", s2.lower())
    if not tokens1 or not tokens2:
        return s1.strip().lower() == s2.strip().lower()
    return tokens1 == tokens2


def calculate_structured_value_accuracy(
    ref_values: list[dict[str, Any]],
    hyp_values: list[dict[str, Any]],
) -> tuple[float, float, float]:
    """Calculate Precision, Recall, and F1 for structured extracted values.

    Returns:
        tuple[precision, recall, f1]
    """
    if not ref_values and not hyp_values:
        return 1.0, 1.0, 1.0
    if not ref_values:
        return 0.0, 1.0, 0.0
    if not hyp_values:
        return 1.0, 0.0, 0.0

    matched_count = 0
    matched_hyp_indices: set[int] = set()

    for r in ref_values:
        r_norm = r.get("normalized_value")
        r_raw = str(r.get("raw_text", "")).strip().lower()

        for idx, h in enumerate(hyp_values):
            if idx in matched_hyp_indices:
                continue
            h_norm = h.get("normalized_value")
            h_raw = str(h.get("raw_text", "")).strip().lower()

            # Match on numeric equality or raw string equality
            if r_norm is not None and h_norm is not None:
                try:
                    if math.isclose(float(r_norm), float(h_norm), rel_tol=1e-3, abs_tol=1e-3):
                        matched_count += 1
                        matched_hyp_indices.add(idx)
                        break
                except (ValueError, TypeError):
                    pass
            elif r_raw and h_raw and _raw_texts_match(r_raw, h_raw):
                matched_count += 1
                matched_hyp_indices.add(idx)
                break

    precision = matched_count / len(hyp_values) if hyp_values else 0.0
    recall = matched_count / len(ref_values) if ref_values else 0.0
    f1 = (2 * precision * recall) / (precision + recall) if (precision + recall) > 0 else 0.0
    return precision, recall, f1


def validate_evidence_reference_format(ref: str) -> bool:
    """Validate whether an evidence reference matches project grounding conventions (ADR-0013).

    Examples: 'page:1#tbl_01', 'page:2#block_5', 'page:1#date_0'
    """
    if not ref or not isinstance(ref, str):
        return False
    pattern = r"^page:(?P<page>\d+)(?:#(?P<anchor>[\w\.\-]+))?$"
    m = re.match(pattern, ref)
    if not m:
        return False
    page_num = int(m.group("page"))
    return page_num >= 1
