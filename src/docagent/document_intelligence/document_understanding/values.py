"""Extracted Value and Quantitative Normalization Engine for DocAgent (Phase 2C).

Extracts and normalizes dates, monetary amounts, percentages, financial ratios,
and quantitative metrics while preserving original raw text and source provenance.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Sequence
from datetime import datetime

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

# Currency patterns
CURRENCY_MAP = {
    "$": "USD",
    "USD": "USD",
    "₹": "INR",
    "INR": "INR",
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

MONETARY_PATTERN = re.compile(
    r"((?:\b(?:USD|INR|EUR|GBP|Rs\.?))|[\$€£¥₹])\s*"
    r"([0-9]{1,3}(?:,[0-9]{3})*(?:\.[0-9]+)?|[0-9]+(?:\.[0-9]+)?)\s*"
    r"(thousand|thousands|million|millions|mn|billion|billions|bn|lakh|lakhs|crore|crores|cr)?\b",
    re.IGNORECASE,
)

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
                for m in MONETARY_PATTERN.finditer(text):
                    sym_raw = m.group(1)
                    num_raw = m.group(2).replace(",", "")
                    scale_raw = m.group(3)

                    currency_iso = CURRENCY_MAP.get(sym_raw.upper(), sym_raw)
                    try:
                        base_val = float(num_raw)
                        multiplier = MULTIPLIER_MAP.get(scale_raw.lower(), 1) if scale_raw else 1
                        normalized_amount = base_val * multiplier
                    except ValueError:
                        continue

                    val_id = f"val_{p.page_number}_{val_idx}"
                    val_idx += 1
                    extracted_values.append(
                        ExtractedValue(
                            value_id=val_id,
                            raw_text=m.group(0).strip(),
                            normalized_value=normalized_amount,
                            value_type=ValueType.MONETARY,
                            currency=currency_iso,
                            unit="currency",
                            period=None,
                            label_context=text[:80],
                            evidence_ref=b.evidence_ref,
                            extraction_method="regex_monetary",
                            confidence=0.95,
                            result_classification=ResultClassification.EXTRACTED,
                            validation_status=ValidationStatus.VALID,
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
