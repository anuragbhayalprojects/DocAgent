"""Deterministic JSON Schema Resolution and Parameter Validation for Capabilities."""

from __future__ import annotations

import copy
import re
from enum import Enum
from pathlib import Path
from typing import Any, cast

from pydantic import BaseModel

UNSUPPORTED_KEYWORDS = {
    "$ref",
    "$schema",
    "allOf",
    "anyOf",
    "oneOf",
    "not",
    "patternProperties",
    "dependentRequired",
}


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
    strict_unsupported: bool = False,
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

    if not isinstance(schema, dict):
        return False, ["Schema must be a dictionary mapping"], [], []

    # Check top-level unsupported keywords
    top_unsupported = set(schema.keys()).intersection(UNSUPPORTED_KEYWORDS)
    if top_unsupported and strict_unsupported:
        validation_errors.append(
            f"Schema contains unsupported validation keywords: {sorted(top_unsupported)}"
        )

    # 1. Check required fields
    required_fields = schema.get("required", [])
    if isinstance(required_fields, (list, tuple, set)):
        for req in required_fields:
            if not isinstance(req, str):
                continue
            if req not in parameters:
                missing_required.append(req)
                validation_errors.append(f"Missing required parameter '{req}'")

    # 2. Check property constraints and types
    properties = schema.get("properties", {})
    if isinstance(properties, dict):
        for param_key, param_val in parameters.items():
            if param_key in properties:
                prop_spec = properties[param_key]
                if isinstance(prop_spec, dict):
                    prop_errors = _validate_property_value(
                        param_key,
                        param_val,
                        prop_spec,
                        strict_unsupported=strict_unsupported,
                    )
                    validation_errors.extend(prop_errors)
            else:
                additional_allowed = schema.get("additionalProperties", True)
                if strict_unknown or additional_allowed is False:
                    unknown_parameters.append(param_key)
                    validation_errors.append(
                        f"Unknown parameter '{param_key}' not allowed by capability schema"
                    )

    is_valid = len(validation_errors) == 0
    return is_valid, validation_errors, missing_required, unknown_parameters


def _validate_property_value(
    key: str,
    val: Any,
    prop_spec: dict[str, Any],
    strict_unsupported: bool = False,
) -> list[str]:
    """Validate a single property value against its JSON schema specification."""
    errors: list[str] = []

    # Check property-level unsupported keywords
    unsupported = set(prop_spec.keys()).intersection(UNSUPPORTED_KEYWORDS)
    if unsupported and strict_unsupported:
        errors.append(
            f"Parameter '{key}' schema contains unsupported keywords: {sorted(unsupported)}"
        )

    expected_type = prop_spec.get("type")

    # Null value handling
    if val is None:
        allowed = [expected_type] if isinstance(expected_type, str) else (expected_type or [])
        if "null" not in allowed:
            errors.append(f"Parameter '{key}' cannot be null; expected {expected_type}")
        return errors

    # Type check
    if expected_type:
        err = _check_type(key, val, expected_type)
        if err:
            errors.append(err)
            return errors

    # Enum constraint
    if "enum" in prop_spec:
        allowed_enum = prop_spec["enum"]
        if isinstance(allowed_enum, (list, tuple, set)):
            cleaned_enum = [e.value if isinstance(e, Enum) else e for e in allowed_enum]
            val_comp = val.value if isinstance(val, Enum) else val
            if val_comp not in cleaned_enum:
                errors.append(
                    f"Parameter '{key}' value {val!r} is not in allowed enum values: {cleaned_enum}"
                )

    # String constraints
    if isinstance(val, (str, Path)):
        s_val = str(val)
        if "minLength" in prop_spec and len(s_val) < prop_spec["minLength"]:
            errors.append(
                f"Parameter '{key}' length {len(s_val)} is less than "
                f"minLength {prop_spec['minLength']}"
            )
        if "maxLength" in prop_spec and len(s_val) > prop_spec["maxLength"]:
            errors.append(
                f"Parameter '{key}' length {len(s_val)} exceeds maxLength {prop_spec['maxLength']}"
            )
        if "pattern" in prop_spec:
            try:
                if not re.search(prop_spec["pattern"], s_val):
                    errors.append(
                        f"Parameter '{key}' does not match pattern '{prop_spec['pattern']}'"
                    )
            except re.error as e:
                errors.append(f"Invalid regex pattern in schema for '{key}': {e}")

    # Numeric constraints
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        if "minimum" in prop_spec and val < prop_spec["minimum"]:
            errors.append(
                f"Parameter '{key}' value {val} is less than minimum {prop_spec['minimum']}"
            )
        if "maximum" in prop_spec and val > prop_spec["maximum"]:
            errors.append(f"Parameter '{key}' value {val} exceeds maximum {prop_spec['maximum']}")
        if "exclusiveMinimum" in prop_spec and val <= prop_spec["exclusiveMinimum"]:
            errors.append(
                f"Parameter '{key}' value {val} must be strictly greater than "
                f"{prop_spec['exclusiveMinimum']}"
            )
        if "exclusiveMaximum" in prop_spec and val >= prop_spec["exclusiveMaximum"]:
            errors.append(
                f"Parameter '{key}' value {val} must be strictly less than "
                f"{prop_spec['exclusiveMaximum']}"
            )

    # Array constraints
    if isinstance(val, (list, tuple, set)):
        items_list = list(val)
        if "minItems" in prop_spec and len(items_list) < prop_spec["minItems"]:
            errors.append(
                f"Parameter '{key}' count {len(items_list)} is less than "
                f"minItems {prop_spec['minItems']}"
            )
        if "maxItems" in prop_spec and len(items_list) > prop_spec["maxItems"]:
            errors.append(
                f"Parameter '{key}' count {len(items_list)} exceeds "
                f"maxItems {prop_spec['maxItems']}"
            )
        if "items" in prop_spec and isinstance(prop_spec["items"], dict):
            item_schema = prop_spec["items"]
            for idx, item in enumerate(items_list):
                item_errs = _validate_property_value(
                    f"{key}[{idx}]",
                    item,
                    item_schema,
                    strict_unsupported=strict_unsupported,
                )
                errors.extend(item_errs)

    # Nested object constraints
    if (
        isinstance(val, dict)
        and "properties" in prop_spec
        and isinstance(prop_spec["properties"], dict)
    ):
        _sub_valid, sub_errs, _, _ = validate_parameters_against_schema(
            val,
            prop_spec,
            strict_unknown=False,
            strict_unsupported=strict_unsupported,
        )
        for sub_e in sub_errs:
            errors.append(f"Nested property '{key}': {sub_e}")

    return errors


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
