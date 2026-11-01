"""Extracted Value and Quantitative Normalization Engine for DocAgent (Phase 2C).

Extracts and normalizes dates, monetary amounts, percentages, financial ratios,
and quantitative metrics while preserving original raw text and source provenance.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Sequence
from datetime import datetime
from typing import Any

from docagent.document_intelligence.canonical_document.models import (
    ExtractedDate,
    ExtractedValue,
    PeriodInfo,
    ValueType,
)
from docagent.document_intelligence.extraction.models import ExtractedPage
from docagent.document_intelligence.validation.models import (
    ResultClassification,
    ValidationStatus,
)

logger = logging.getLogger(__name__)

# Currency patterns and aliases
CURRENCY_ALIASES: dict[str, str] = {
    "$": "USD",
    "USD": "USD",
    "US$": "USD",
    "₹": "INR",
    "INR": "INR",
    "RS.": "INR",
    "RS": "INR",
    "RUPEES": "INR",
    "INDIAN RUPEES": "INR",
    "€": "EUR",
    "EUR": "EUR",
    "£": "GBP",
    "GBP": "GBP",
    "¥": "JPY",
    "JPY": "JPY",
}

# Backward compatibility alias
CURRENCY_MAP = {
    "$": "USD",
    "USD": "USD",
    "₹": "INR",
    "INR": "INR",
    "RS.": "INR",
    "RS": "INR",
    "Rs.": "INR",
    "Rs": "INR",
    "€": "EUR",
    "EUR": "EUR",
    "£": "GBP",
    "GBP": "GBP",
    "¥": "JPY",
    "JPY": "JPY",
}

MULTIPLIER_MAP = {
    "thousand": 1_000,
    "thousands": 1_000,
    "lakh": 100_000,
    "lakhs": 100_000,
    "lac": 100_000,
    "million": 1_000_000,
    "millions": 1_000_000,
    "mn": 1_000_000,
    "m": 1_000_000,
    "crore": 10_000_000,
    "crores": 10_000_000,
    "cr": 10_000_000,
    "billion": 1_000_000_000,
    "billions": 1_000_000_000,
    "bn": 1_000_000_000,
    "b": 1_000_000_000,
}

CURRENCY_REGEX = r"(?:(?:USD|INR|EUR|GBP|JPY|Rupees|Indian\s+Rupees|US\$)\b|Rs\.?|[\$€£¥₹])"
SCALE_REGEX = (
    r"(?:thousand|thousands|million|millions|mn|billion|billions|bn|lakh|lakhs|lac|crore|crores|cr)"
)
NUM_REGEX = r"(?:[0-9]{1,3}(?:,[0-9]{1,4})*(?:\.[0-9]+)?|[0-9]+(?:\.[0-9]+)?)"

# 1. Enclosed accounting parentheses: (USD 750,000), (₹25,00,000), (1,250,000 INR), (1.25 crore INR)
PAREN_CURRENCY_PATTERN = re.compile(
    r"\(\s*(?:([-−])\s*)?(?:"
    rf"({CURRENCY_REGEX})(?:\s*([-−]))?\s*({NUM_REGEX})(?:\s*({SCALE_REGEX}))?"
    r"|"
    rf"(?:([-−])\s*)?({NUM_REGEX})(?:\s*({SCALE_REGEX}))?\s*({CURRENCY_REGEX})"
    r")\s*\)",
    re.IGNORECASE,
)

# 2. Currency outside before parentheses: INR (1.25 crore), USD (750,000)
CURRENCY_PAREN_PATTERN = re.compile(
    rf"({CURRENCY_REGEX})\s*\(\s*(?:([-−])\s*)?({NUM_REGEX})(?:\s*({SCALE_REGEX}))?\s*\)",
    re.IGNORECASE,
)

# 3. Currency outside after parentheses: (750,000) USD
PAREN_TRAILING_CURRENCY_PATTERN = re.compile(
    rf"\(\s*(?:([-−])\s*)?({NUM_REGEX})(?:\s*({SCALE_REGEX}))?\s*\)\s*({CURRENCY_REGEX})\b",
    re.IGNORECASE,
)

# 4. Standard prefix: -USD 500,000, -$500,000, ₹1,25,00,000, Rs. 25 lakh
PREFIX_CURRENCY_PATTERN = re.compile(
    rf"(?:([-−])\s*)?({CURRENCY_REGEX})(?:\s*([-−]))?\s*({NUM_REGEX})(?:\s*({SCALE_REGEX}))?\b",
    re.IGNORECASE,
)

# 5. Standard suffix: 1,250,000 INR, -1,250,000 INR
SUFFIX_CURRENCY_PATTERN = re.compile(
    rf"(?:([-−])\s*)?({NUM_REGEX})(?:\s*({SCALE_REGEX}))?\s*({CURRENCY_REGEX})\b",
    re.IGNORECASE,
)

# Primary pattern preserved for legacy/backward compatibility
MONETARY_PATTERN = PREFIX_CURRENCY_PATTERN


def normalize_currency(curr_raw: str) -> str:
    """Normalize currency symbol or alias to standard ISO 4217 code."""
    cleaned = re.sub(r"\s+", " ", curr_raw.strip().upper())
    if cleaned in CURRENCY_ALIASES:
        return CURRENCY_ALIASES[cleaned]
    stripped_dot = cleaned.rstrip(".")
    if stripped_dot in CURRENCY_ALIASES:
        return CURRENCY_ALIASES[stripped_dot]
    return curr_raw.strip()


def validate_number_grouping(num_str: str) -> tuple[bool, float | None]:
    """Validate comma grouping according to Western or South Asian (Indian) conventions.

    Western: e.g. 1,000,000 (1-3 leading digits, then groups of 3)
    Indian: e.g. 1,25,00,000 (1-2 leading digits, optional intermediate groups of 2,
    last group of 3)
    Ungrouped: e.g. 12500000

    Returns (is_valid, parsed_float_or_None).
    """
    if not num_str:
        return False, None
    parts = num_str.split(".")
    if len(parts) > 2:
        return False, None
    int_part = parts[0]
    if "," not in int_part:
        try:
            return True, float(num_str)
        except ValueError:
            return False, None
    groups = int_part.split(",")
    if not groups or not all(g.isdigit() for g in groups):
        return False, None

    # Western grouping check:
    is_western = (1 <= len(groups[0]) <= 3) and all(len(g) == 3 for g in groups[1:])

    # Indian grouping check:
    is_indian = False
    if 1 <= len(groups[0]) <= 2:
        if len(groups) == 2:
            is_indian = len(groups[1]) == 3
        elif len(groups) > 2:
            is_indian = all(len(g) == 2 for g in groups[1:-1]) and (len(groups[-1]) == 3)

    if is_western or is_indian:
        try:
            return True, float(num_str.replace(",", ""))
        except ValueError:
            return False, None
    return False, None


PERCENTAGE_PATTERN = re.compile(
    r"([+-]?[0-9]+(?:\.[0-9]+)?)\s*%",
)

RATIO_PATTERN = re.compile(
    r"\b([0-9]+(?:\.[0-9]+)?)\s*(?::|to)\s*([0-9]+(?:\.[0-9]+)?)\b|\b([0-9]+(?:\.[0-9]+)?)\s*x\b",
    re.IGNORECASE,
)

DATE_PATTERN_ISO = re.compile(r"\b([12][0-9]{3})[-/](0[1-9]|1[0-2])[-/](0[1-9]|[12][0-9]|3[01])\b")
DATE_PATTERN_DMY = re.compile(
    r"\b(0?[1-9]|[12][0-9]|3[01])\s+"
    r"(January|February|March|April|May|June|July|August|September|October|November|December)\s+"
    r"([12][0-9]{3})\b",
    re.IGNORECASE,
)
DATE_PATTERN_MDY = re.compile(
    r"\b(January|February|March|April|May|June|July|August|September|October|November|December)\s+"
    r"(0?[1-9]|[12][0-9]|3[01]),?\s+([12][0-9]{3})\b",
    re.IGNORECASE,
)

PERIOD_PATTERN = re.compile(
    r"\b(FY\s*[0-9]{2,4}(?:-[0-9]{2,4})?|Q[1-4]\s*FY\s*[0-9]{2,4}|"
    r"Year\s+ended\s+March\s+31,?\s+[0-9]{4})\b",
    re.IGNORECASE,
)


class ValueExtractor:
    """Extracts, parses, and normalizes quantitative, temporal, and monetary values."""

    def __init__(self) -> None:
        pass

    def _extract_monetary_from_text(self, text: str) -> list[dict[str, Any]]:
        """Extract monetary values supporting Indian/Western grouping and accounting signs."""
        matches: list[tuple[int, str, str, str, str | None, bool]] = []
        spans: list[tuple[int, int]] = []

        def check_overlap(start: int, end: int) -> bool:
            return any(not (end <= s or start >= e) for s, e in spans)

        # 1. Enclosed accounting parentheses: (USD 750,000), (₹25,00,000), (1,250,000 INR)
        for m in PAREN_CURRENCY_PATTERN.finditer(text):
            if check_overlap(m.start(), m.end()):
                continue
            g = m.groups()
            if g[1] is not None:
                # prefix currency inside parentheses
                curr, num, scale = g[1], g[3], g[4]
            else:
                # suffix currency inside parentheses
                curr, num, scale = g[8], g[6], g[7]
            spans.append((m.start(), m.end()))
            matches.append((m.start(), m.group(0).strip(), curr, num, scale, True))

        # 2. Currency outside before parentheses: INR (1.25 crore), USD (750,000)
        for m in CURRENCY_PAREN_PATTERN.finditer(text):
            if check_overlap(m.start(), m.end()):
                continue
            curr, num, scale = m.group(1), m.group(3), m.group(4)
            spans.append((m.start(), m.end()))
            matches.append((m.start(), m.group(0).strip(), curr, num, scale, True))

        # 3. Currency outside after parentheses: (750,000) USD
        for m in PAREN_TRAILING_CURRENCY_PATTERN.finditer(text):
            if check_overlap(m.start(), m.end()):
                continue
            num, scale, curr = m.group(2), m.group(3), m.group(4)
            spans.append((m.start(), m.end()))
            matches.append((m.start(), m.group(0).strip(), curr, num, scale, True))

        # 4. Standard prefix: -USD 500,000, -$500,000, ₹1,25,00,000, Rs. 25 lakh
        for m in PREFIX_CURRENCY_PATTERN.finditer(text):
            if check_overlap(m.start(), m.end()):
                continue
            m1, curr, m2, num, scale = m.group(1), m.group(2), m.group(3), m.group(4), m.group(5)
            is_neg = bool(m1 or m2)
            spans.append((m.start(), m.end()))
            matches.append((m.start(), m.group(0).strip(), curr, num, scale, is_neg))

        # 5. Standard suffix: 1,250,000 INR, -1,250,000 INR
        for m in SUFFIX_CURRENCY_PATTERN.finditer(text):
            if check_overlap(m.start(), m.end()):
                continue
            m1, num, scale, curr = m.group(1), m.group(2), m.group(3), m.group(4)
            is_neg = bool(m1)
            spans.append((m.start(), m.end()))
            matches.append((m.start(), m.group(0).strip(), curr, num, scale, is_neg))

        matches.sort(key=lambda x: x[0])
        results: list[dict[str, Any]] = []
        for _start, raw, curr_sym, num_raw, scale_raw, is_neg in matches:
            curr_iso = normalize_currency(curr_sym)
            mult = MULTIPLIER_MAP.get(scale_raw.lower(), 1) if scale_raw else 1
            valid_grp, base_val = validate_number_grouping(num_raw)
            if valid_grp and base_val is not None:
                norm_val = base_val * mult
                status = ValidationStatus.VALID
                cls = ResultClassification.EXTRACTED
                conf = 0.95
            else:
                try:
                    norm_val = float(num_raw.replace(",", "")) * mult
                except ValueError:
                    continue
                status = ValidationStatus.WARNING
                cls = ResultClassification.UNVERIFIED
                conf = 0.50

            if is_neg:
                norm_val = -abs(norm_val)

            results.append(
                {
                    "raw_text": raw,
                    "currency": curr_iso,
                    "normalized_value": norm_val,
                    "validation_status": status,
                    "result_classification": cls,
                    "confidence": conf,
                }
            )
        return results

    def extract_values(
        self, pages: Sequence[ExtractedPage]
    ) -> tuple[list[ExtractedValue], list[ExtractedDate], PeriodInfo | None]:
        """Extract structured values, metadata dates, and primary reporting period."""
        if not pages:
            return [], [], None

        extracted_values: list[ExtractedValue] = []
        relevant_dates: list[ExtractedDate] = []
        primary_period: PeriodInfo | None = None
        val_idx = 1

        for p in pages:
            for b in p.blocks:
                text = b.text
                if not text:
                    continue

                # 1. Monetary Amounts
                for item in self._extract_monetary_from_text(text):
                    val_id = f"val_{p.page_number}_{val_idx}"
                    val_idx += 1
                    extracted_values.append(
                        ExtractedValue(
                            value_id=val_id,
                            raw_text=item["raw_text"],
                            normalized_value=item["normalized_value"],
                            value_type=ValueType.MONETARY,
                            currency=item["currency"],
                            unit="currency",
                            period=None,
                            label_context=text[:80],
                            evidence_ref=b.evidence_ref,
                            extraction_method="regex_monetary",
                            confidence=item["confidence"],
                            result_classification=item["result_classification"],
                            validation_status=item["validation_status"],
                        )
                    )

                # 2. Percentages
                for m in PERCENTAGE_PATTERN.finditer(text):
                    num_raw = m.group(1)
                    try:
                        pct_val = float(num_raw)
                    except ValueError:
                        continue

                    val_id = f"val_{p.page_number}_{val_idx}"
                    val_idx += 1
                    extracted_values.append(
                        ExtractedValue(
                            value_id=val_id,
                            raw_text=m.group(0).strip(),
                            normalized_value=pct_val,
                            value_type=ValueType.PERCENTAGE,
                            currency=None,
                            unit="percent",
                            period=None,
                            label_context=text[:80],
                            evidence_ref=b.evidence_ref,
                            extraction_method="regex_percentage",
                            confidence=0.98,
                            result_classification=ResultClassification.EXTRACTED,
                            validation_status=ValidationStatus.VALID,
                        )
                    )

                # 3. Financial Ratios
                for m in RATIO_PATTERN.finditer(text):
                    ratio_str = m.group(0).strip()
                    val_id = f"val_{p.page_number}_{val_idx}"
                    val_idx += 1
                    extracted_values.append(
                        ExtractedValue(
                            value_id=val_id,
                            raw_text=ratio_str,
                            normalized_value=ratio_str,
                            value_type=ValueType.RATIO,
                            currency=None,
                            unit="ratio",
                            period=None,
                            label_context=text[:80],
                            evidence_ref=b.evidence_ref,
                            extraction_method="regex_ratio",
                            confidence=0.90,
                            result_classification=ResultClassification.EXTRACTED,
                            validation_status=ValidationStatus.VALID,
                        )
                    )

                # 4. Dates
                for m in DATE_PATTERN_ISO.finditer(text):
                    iso_str = f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
                    self._add_date(
                        iso_str=iso_str,
                        raw_text=m.group(0),
                        p_num=p.page_number,
                        evidence_ref=b.evidence_ref,
                        extracted_values=extracted_values,
                        relevant_dates=relevant_dates,
                        val_idx=val_idx,
                    )
                    val_idx += 1

                for m in DATE_PATTERN_DMY.finditer(text):
                    try:
                        dt = datetime.strptime(
                            f"{m.group(1)} {m.group(2)} {m.group(3)}", "%d %B %Y"
                        )
                        iso_str = dt.strftime("%Y-%m-%d")
                    except ValueError:
                        continue
                    self._add_date(
                        iso_str=iso_str,
                        raw_text=m.group(0),
                        p_num=p.page_number,
                        evidence_ref=b.evidence_ref,
                        extracted_values=extracted_values,
                        relevant_dates=relevant_dates,
                        val_idx=val_idx,
                    )
                    val_idx += 1

                for m in DATE_PATTERN_MDY.finditer(text):
                    try:
                        dt = datetime.strptime(
                            f"{m.group(1)} {m.group(2)} {m.group(3)}", "%B %d %Y"
                        )
                        iso_str = dt.strftime("%Y-%m-%d")
                    except ValueError:
                        continue
                    self._add_date(
                        iso_str=iso_str,
                        raw_text=m.group(0),
                        p_num=p.page_number,
                        evidence_ref=b.evidence_ref,
                        extracted_values=extracted_values,
                        relevant_dates=relevant_dates,
                        val_idx=val_idx,
                    )
                    val_idx += 1

                # 5. Reporting Period
                if not primary_period:
                    pm = PERIOD_PATTERN.search(text)
                    if pm:
                        p_raw = pm.group(1).strip()
                        primary_period = PeriodInfo(
                            period_type="fiscal_year" if "FY" in p_raw else "reporting_period",
                            fiscal_year=p_raw,
                            raw_text=p_raw,
                        )

        return extracted_values, relevant_dates, primary_period

    def _add_date(
        self,
        iso_str: str,
        raw_text: str,
        p_num: int,
        evidence_ref: str,
        extracted_values: list[ExtractedValue],
        relevant_dates: list[ExtractedDate],
        val_idx: int,
    ) -> None:
        """Helper to append ExtractedValue and ExtractedDate instances."""
        extracted_values.append(
            ExtractedValue(
                value_id=f"val_{p_num}_{val_idx}",
                raw_text=raw_text.strip(),
                normalized_value=iso_str,
                value_type=ValueType.DATE,
                currency=None,
                unit="date",
                period=None,
                label_context=None,
                evidence_ref=evidence_ref,
                extraction_method="regex_date",
                confidence=0.96,
                result_classification=ResultClassification.EXTRACTED,
                validation_status=ValidationStatus.VALID,
            )
        )
        relevant_dates.append(
            ExtractedDate(
                date_type="document_date" if p_num == 1 else "mentioned_date",
                raw_text=raw_text.strip(),
                iso_date=iso_str,
                confidence=0.95,
                evidence_ref=evidence_ref,
            )
        )
