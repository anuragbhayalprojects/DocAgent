"""Deterministic JSON Schema Resolution and Parameter Validation for Capabilities."""

from __future__ import annotations

import copy
from enum import Enum
from pathlib import Path
from typing import Any, cast

from pydantic import BaseModel


def sanitize_json_serializable(data: Any) -> Any:
    """Recursively convert arbitrary objects to standard JSON-serializable primitives."""
    if isinstance(data, (str, int, float, bool)) or data is None:
        return data
    if isinstance(data, Enum):
        return data.value
    if isinstance(data, Path):
        return str(data)
    if isinstance(data, dict):
        return {str(k): sanitize_json_serializable(v) for k, v in data.items()}
    if isinstance(data, (list, tuple, set)):
        return [sanitize_json_serializable(v) for v in data]
    if isinstance(data, BaseModel):
        return data.model_dump()
    if hasattr(data, "model_json_schema"):
        return data.model_json_schema()
    return str(data)


def resolve_json_schema(model_or_dict: Any) -> dict[str, Any]:
    """Construct a standardized JSON Schema dictionary from a Pydantic model or mapping."""
    if model_or_dict is None:
        return {"type": "object", "properties": {}, "additionalProperties": True}

    if isinstance(model_or_dict, type) and issubclass(model_or_dict, BaseModel):
        schema = model_or_dict.model_json_schema()
        return cast(dict[str, Any], sanitize_json_serializable(schema))

    if isinstance(model_or_dict, BaseModel):
        schema = model_or_dict.__class__.model_json_schema()
        return cast(dict[str, Any], sanitize_json_serializable(schema))

    if isinstance(model_or_dict, dict):
        schema_copy = copy.deepcopy(model_or_dict)
        if "type" not in schema_copy:
            schema_copy["type"] = "object"
        if "properties" not in schema_copy and "required" not in schema_copy:
            # Wrap as object properties if simple key-value description was passed
            schema_copy = {
                "type": "object",
                "properties": {k: {"description": str(v)} for k, v in schema_copy.items()},
            }
        return cast(dict[str, Any], sanitize_json_serializable(schema_copy))

    return {"type": "object", "properties": {}, "additionalProperties": True}


def validate_parameters_against_schema(
    parameters: dict[str, Any],
    schema: dict[str, Any],
    strict_unknown: bool = False,
) -> tuple[bool, list[str], list[str], list[str]]:
    """Validate parameter dictionary against JSON Schema.

    Returns:
        (is_valid, validation_errors, missing_required, unknown_parameters)
    """
    validation_errors: list[str] = []
    missing_required: list[str] = []
    unknown_parameters: list[str] = []

    if not isinstance(parameters, dict):
        return False, ["Parameters must be a dictionary mapping"], [], []

    # 1. Check required fields
    required_fields = schema.get("required", [])
    if isinstance(required_fields, list):
        for req in required_fields:
            if req not in parameters:
                missing_required.append(req)
                validation_errors.append(f"Missing required parameter '{req}'")

    # 2. Check property types
    properties = schema.get("properties", {})
    if isinstance(properties, dict):
        for param_key, param_val in parameters.items():
            if param_key in properties:
                prop_spec = properties[param_key]
                if isinstance(prop_spec, dict):
                    expected_type = prop_spec.get("type")
                    if expected_type and param_val is not None:
                        err = _check_type(param_key, param_val, expected_type)
                        if err:
                            validation_errors.append(err)
            else:
                additional_allowed = schema.get("additionalProperties", True)
                if strict_unknown or additional_allowed is False:
                    unknown_parameters.append(param_key)
                    validation_errors.append(
                        f"Unknown parameter '{param_key}' not allowed by capability schema"
                    )

    is_valid = len(validation_errors) == 0
    return is_valid, validation_errors, missing_required, unknown_parameters


def _check_type(key: str, val: Any, expected: str | list[str]) -> str | None:
    """Check value type against expected JSON schema type string."""
    allowed_types = [expected] if isinstance(expected, str) else expected

    type_checks = {
        "string": lambda v: isinstance(v, (str, Path)),
        "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
        "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
        "boolean": lambda v: isinstance(v, bool),
        "array": lambda v: isinstance(v, (list, tuple, set)),
        "object": lambda v: isinstance(v, dict),
        "null": lambda v: v is None,
    }

    matched = any(type_checks.get(t, lambda v: True)(val) for t in allowed_types)
    if not matched:
        return f"Parameter '{key}' has invalid type '{type(val).__name__}'; expected {expected}"
    return None
