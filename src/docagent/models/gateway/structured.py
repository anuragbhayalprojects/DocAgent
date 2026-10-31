"""DocAgent Structured Output Validation & Parsing.

Extracts, cleans, and strictly validates model responses against Pydantic schemas.
Guarantees unvalidated model text is never treated as a trusted application object.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from docagent.models.gateway.exceptions import StructuredOutputValidationError

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

# Regex to extract ```json ... ``` or ``` ... ``` code blocks
JSON_BLOCK_REGEX = re.compile(r"```(?:json)?\s*([\s\S]*?)\s*```", re.IGNORECASE)


class StructuredOutputValidator:
    """Parses and validates raw model text responses against Pydantic schemas."""

    @staticmethod
    def extract_json_string(text: str) -> str:
        """Extract JSON substring from model output, stripping markdown and commentary."""
        trimmed = text.strip()
        if not trimmed:
            raise StructuredOutputValidationError(
                "Model returned empty content when structured output was expected",
                raw_content=text,
            )

        # 1. Check for markdown code fences
        match = JSON_BLOCK_REGEX.search(trimmed)
        if match:
            candidate = match.group(1).strip()
            if candidate:
                return candidate

        # 2. Check if whole string is valid JSON directly
        if (trimmed.startswith("{") and trimmed.endswith("}")) or (
            trimmed.startswith("[") and trimmed.endswith("]")
        ):
            return trimmed

        # 3. Locate outer-most JSON object brackets
        first_brace = trimmed.find("{")
        last_brace = trimmed.rfind("}")
        if first_brace != -1 and last_brace != -1 and last_brace > first_brace:
            return trimmed[first_brace : last_brace + 1]

        # 4. Locate outer-most JSON array brackets
        first_bracket = trimmed.find("[")
        last_bracket = trimmed.rfind("]")
        if first_bracket != -1 and last_bracket != -1 and last_bracket > first_bracket:
            return trimmed[first_bracket : last_bracket + 1]

        return trimmed

    @classmethod
    def parse_and_validate(cls, text: str, schema: type[T]) -> tuple[T, dict[str, Any]]:
        """Parse raw text, extract JSON, and validate against Pydantic schema model.

        Returns tuple of (validated_model_instance, parsed_json_dict).
        Raises StructuredOutputValidationError on invalid JSON or schema violations.
        """
        raw_json_str = cls.extract_json_string(text)

        # Parse JSON
        try:
            parsed_data = json.loads(raw_json_str)
        except json.JSONDecodeError as e:
            logger.warning("Failed to decode JSON from model response: %s", e)
            raise StructuredOutputValidationError(
                f"Model response is not valid JSON ({e.msg} at line {e.lineno} col {e.colno})",
                raw_content=text,
            ) from e

        # Validate against schema
        if not isinstance(parsed_data, dict):
            t_name = type(parsed_data).__name__
            raise StructuredOutputValidationError(
                f"Expected top-level JSON object for schema '{schema.__name__}', got {t_name}",
                raw_content=text,
            )

        try:
            validated = schema.model_validate(parsed_data)
            return validated, parsed_data
        except ValidationError as e:
            error_count = e.error_count()
            sample_errors = [f"{err['loc']}: {err['msg']}" for err in e.errors()[:3]]
            summary = "; ".join(sample_errors)
            logger.warning(
                "Schema validation failed for '%s' (%d errors): %s",
                schema.__name__,
                error_count,
                summary,
            )
            raise StructuredOutputValidationError(
                f"Model response violated schema '{schema.__name__}' "
                f"({error_count} errors: {summary})",
                raw_content=text,
            ) from e
