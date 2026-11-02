"""Strict Expression Parser and Parameter Binding Grammar for Skills (Milestone 2F.2).

Enforces an allowlisted grammar for parameter binding expressions (${inputs...}, ${steps...}),
strictly prohibiting Python eval(), exec(), template engines, or arbitrary code execution.
"""

from __future__ import annotations

import re
from typing import Any

from docagent.skills.exceptions import ParameterBindingError

# Allowlisted expression syntax: ${root.field1.field2[0]}
# Only alphanumeric, underscores, dots, and integer indexing
EXPRESSION_REGEX = re.compile(r"\$\{([a-zA-Z0-9_]+(?:(?:\.[a-zA-Z0-9_]+)|(?:\[\d+\]))*)\}")
EXACT_EXPRESSION_REGEX = re.compile(r"^\$\{([a-zA-Z0-9_]+(?:(?:\.[a-zA-Z0-9_]+)|(?:\[\d+\]))*)\}$")
PATH_STRICT_REGEX = re.compile(r"^[a-zA-Z0-9_]+(?:\.[a-zA-Z0-9_]+|\[\d+\])*$")

PROHIBITED_IDENTIFIERS = frozenset(
    {
        "__class__",
        "__init__",
        "__subclasses__",
        "__globals__",
        "__builtins__",
        "__import__",
        "eval",
        "exec",
        "subprocess",
        "system",
        "env",
        "os",
        "sys",
        "shutil",
    }
)


def extract_expression_references(value: Any) -> set[str]:
    """Extract all expression reference paths (${...}) found inside a nested structure."""
    refs: set[str] = set()

    if isinstance(value, str):
        for match in EXPRESSION_REGEX.finditer(value):
            refs.add(match.group(1))
    elif isinstance(value, dict):
        for v in value.values():
            refs.update(extract_expression_references(v))
    elif isinstance(value, (list, tuple, set)):
        for item in value:
            refs.update(extract_expression_references(item))

    return refs


def parse_path_tokens(path_str: str) -> list[str | int]:
    """Parse a path string like 'steps.ingest.output.tables[0].columns' into tokens."""
    if not path_str or not PATH_STRICT_REGEX.match(path_str):
        raise ParameterBindingError(
            f"Invalid path syntax: '{path_str}'. Only alphanumeric characters, "
            "underscores, dots, and integer indexing allowed."
        )
    tokens: list[str | int] = []
    # Split by dot and bracket indexing
    raw_parts = re.findall(r"([a-zA-Z0-9_]+)|\[(\d+)\]", path_str)
    for idx_num, (ident, idx) in enumerate(raw_parts):
        if ident:
            if idx_num > 0 and ident.lower() in PROHIBITED_IDENTIFIERS:
                raise ParameterBindingError(
                    f"Security violation: Prohibited identifier '{ident}' in '${{{path_str}}}'"
                )
            tokens.append(ident)
        elif idx:
            tokens.append(int(idx))
    return tokens


def resolve_reference(path_str: str, context: dict[str, Any]) -> Any:
    """Resolve a single reference path (e.g. 'inputs.doc_path') against context.

    Context layout expected:
    {
        "inputs": {"doc_path": "..."},
        "steps": {
            "ingest": {
                "output": {"id": "doc-123", ...}
            }
        }
    }
    """
    tokens = parse_path_tokens(path_str)
    if not tokens:
        raise ParameterBindingError(f"Empty reference expression '${{{path_str}}}'")

    root = str(tokens[0])
    if root not in ("inputs", "steps"):
        raise ParameterBindingError(
            f"Security violation: Invalid expression root '{root}' in '${{{path_str}}}'. "
            "Expressions must begin with either 'inputs' or 'steps'."
        )

    current: Any = context.get(root)
    if current is None:
        raise ParameterBindingError(
            f"Unresolved reference '${{{path_str}}}': Root category '{root}' missing from context."
        )

    # Validate steps path structure: must be steps.<step_id>.output...
    if root == "steps":
        if len(tokens) < 3 or tokens[2] != "output":
            raise ParameterBindingError(
                f"Malformed step reference '${{{path_str}}}'. "
                "Step references must follow '${steps.<step_id>.output...}' pattern."
            )
        step_id = str(tokens[1])
        if isinstance(current, dict) and step_id not in current:
            raise ParameterBindingError(
                f"Unresolved reference '${{{path_str}}}': "
                f"Step '{step_id}' has not executed or has no output."
            )

    for i in range(1, len(tokens)):
        token = tokens[i]
        if isinstance(token, str):
            if isinstance(current, dict):
                if token in current:
                    val = current[token]
                    if callable(val):
                        raise ParameterBindingError(
                            f"Security violation: Accessing callable method '{token}' "
                            f"is prohibited in '${{{path_str}}}'."
                        )
                    current = val
                else:
                    if hasattr(current, token) and callable(getattr(current, token)):
                        raise ParameterBindingError(
                            f"Security violation: Accessing callable method '{token}' "
                            f"is prohibited in '${{{path_str}}}'."
                        )
                    available = list(current.keys())
                    raise ParameterBindingError(
                        f"Unresolved reference '${{{path_str}}}': Field '{token}' not found. "
                        f"Available fields: {available}"
                    )
            elif hasattr(current, token) and not str(token).startswith("_"):
                val = getattr(current, token)
                if callable(val):
                    raise ParameterBindingError(
                        f"Security violation: Accessing callable method '{token}' "
                        f"is prohibited in '${{{path_str}}}'."
                    )
                current = val
            else:
                raise ParameterBindingError(
                    f"Unresolved reference '${{{path_str}}}': Cannot traverse key '{token}' "
                    f"on object of type '{type(current).__name__}'."
                )
        elif isinstance(token, int):
            if isinstance(current, (list, tuple)):
                if token < 0 or token >= len(current):
                    raise ParameterBindingError(
                        f"Index out of range '${{{path_str}}}': Index [{token}] "
                        f"exceeds collection length {len(current)}."
                    )
                current = current[token]
            else:
                curr_type = type(current).__name__
                raise ParameterBindingError(
                    f"Cannot apply integer index [{token}] to non-sequence '{curr_type}' "
                    f"in '${{{path_str}}}'."
                )

    return current


def resolve_parameter_value(value: Any, context: dict[str, Any]) -> Any:
    """Recursively resolve expressions in a parameter value or nested structure."""
    if isinstance(value, str):
        # 1. Exact expression: preserve exact native type of resolved value
        exact_match = EXACT_EXPRESSION_REGEX.match(value)
        if exact_match:
            ref_path = exact_match.group(1)
            return resolve_reference(ref_path, context)

        # 2. Embedded expression within string: string interpolation
        if "${" in value:

            def _replacer(match: re.Match[str]) -> str:
                ref_path = match.group(1)
                resolved = resolve_reference(ref_path, context)
                if resolved is None:
                    return ""
                return str(resolved)

            return EXPRESSION_REGEX.sub(_replacer, value)

        return value

    if isinstance(value, dict):
        return {k: resolve_parameter_value(v, context) for k, v in value.items()}

    if isinstance(value, list):
        return [resolve_parameter_value(item, context) for item in value]

    if isinstance(value, tuple):
        return tuple(resolve_parameter_value(item, context) for item in value)

    return value


def resolve_step_parameters(
    step_parameters: dict[str, Any], context: dict[str, Any]
) -> dict[str, Any]:
    """Resolve all expressions in a step's parameter mapping."""
    resolved: dict[str, Any] = {}
    for param_name, param_val in step_parameters.items():
        resolved[param_name] = resolve_parameter_value(param_val, context)
    return resolved
