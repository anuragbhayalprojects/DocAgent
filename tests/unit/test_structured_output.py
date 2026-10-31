"""Unit tests for Structured Output extraction and Pydantic validation."""

import pytest
from pydantic import BaseModel, Field

from docagent.models.gateway.exceptions import StructuredOutputValidationError
from docagent.models.gateway.structured import StructuredOutputValidator


class FinancialRatioExtraction(BaseModel):
    company_name: str
    current_ratio: float = Field(ge=0.0)
    debt_to_equity: float = Field(ge=0.0)
    is_solvent: bool


def test_clean_json_validation() -> None:
    """Verify validation of clean, raw JSON."""
    raw = (
        '{"company_name": "Acme Corp", "current_ratio": 2.1, '
        '"debt_to_equity": 0.8, "is_solvent": true}'
    )
    model, data = StructuredOutputValidator.parse_and_validate(raw, FinancialRatioExtraction)

    assert isinstance(model, FinancialRatioExtraction)
    assert model.company_name == "Acme Corp"
    assert model.current_ratio == 2.1
    assert model.is_solvent is True
    assert data["company_name"] == "Acme Corp"


def test_markdown_code_block_stripping() -> None:
    """Verify extraction of JSON wrapped in ```json ... ``` markdown code fences."""
    raw = """Here is the extracted financial information:
```json
{
  "company_name": "Globex Inc",
  "current_ratio": 1.75,
  "debt_to_equity": 0.5,
  "is_solvent": true
}
```
Please let me know if you need more details."""
    model, _ = StructuredOutputValidator.parse_and_validate(raw, FinancialRatioExtraction)

    assert model.company_name == "Globex Inc"
    assert model.current_ratio == 1.75


def test_raw_bracket_extraction_with_leading_and_trailing_text() -> None:
    """Verify extraction when model includes conversational text without code fences."""
    raw = (
        'Sure, the result is: {"company_name": "Initech", "current_ratio": 3.0, '
        '"debt_to_equity": 0.1, "is_solvent": true} Hope that helps!'
    )
    model, _ = StructuredOutputValidator.parse_and_validate(raw, FinancialRatioExtraction)

    assert model.company_name == "Initech"
    assert model.current_ratio == 3.0


def test_empty_content_raises_validation_error() -> None:
    """Verify empty model response raises StructuredOutputValidationError."""
    with pytest.raises(StructuredOutputValidationError, match="empty content"):
        StructuredOutputValidator.parse_and_validate("   ", FinancialRatioExtraction)


def test_malformed_json_raises_validation_error() -> None:
    """Verify invalid JSON syntax raises StructuredOutputValidationError."""
    raw = '{"company_name": "Broken", "current_ratio": 2.1, '
    with pytest.raises(StructuredOutputValidationError, match="not valid JSON"):
        StructuredOutputValidator.parse_and_validate(raw, FinancialRatioExtraction)


def test_schema_violation_raises_validation_error() -> None:
    """Verify field type mismatch or missing fields raise StructuredOutputValidationError."""
    # current_ratio must be ge 0.0; negative triggers validation error
    raw = (
        '{"company_name": "Bad Ratio", "current_ratio": -1.5, '
        '"debt_to_equity": 0.5, "is_solvent": true}'
    )
    with pytest.raises(StructuredOutputValidationError, match="violated schema"):
        StructuredOutputValidator.parse_and_validate(raw, FinancialRatioExtraction)


def test_non_dict_json_raises_validation_error() -> None:
    """Verify top-level array or scalar raises error for object schemas."""
    raw = "[1, 2, 3]"
    with pytest.raises(StructuredOutputValidationError, match="Expected top-level JSON object"):
        StructuredOutputValidator.parse_and_validate(raw, FinancialRatioExtraction)
