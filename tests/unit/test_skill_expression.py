"""Unit Tests for Skill Expression Grammar and Parameter Binding (Milestone 2F.2)."""

from __future__ import annotations

from typing import Any

import pytest

from docagent.skills.exceptions import ParameterBindingError
from docagent.skills.expression import (
    extract_expression_references,
    resolve_parameter_value,
    resolve_reference,
    resolve_step_parameters,
)


class TestSkillExpressionResolver:
    """Test suite for allowlisted parameter binding grammar."""

    def test_resolve_input_reference_primitive(self) -> None:
        """Verify resolving ${inputs.x} returns exact primitive value."""
        context = {"inputs": {"document_path": "data/doc.pdf", "max_pages": 10, "is_active": True}}

        assert resolve_reference("inputs.document_path", context) == "data/doc.pdf"
        assert resolve_reference("inputs.max_pages", context) == 10
        assert resolve_reference("inputs.is_active", context) is True

    def test_resolve_step_output_nested_reference(self) -> None:
        """Verify resolving ${steps.x.output.y} handles nested dictionaries and sequences."""
        context = {
            "inputs": {},
            "steps": {
                "ingest": {
                    "output": {
                        "document_id": "doc_999",
                        "metadata": {"title": "Annual Report"},
                        "tables": [{"id": "t1", "rows": 5}, {"id": "t2", "rows": 10}],
                    }
                }
            },
        }

        assert resolve_reference("steps.ingest.output.document_id", context) == "doc_999"
        assert resolve_reference("steps.ingest.output.metadata.title", context) == "Annual Report"
        assert resolve_reference("steps.ingest.output.tables[0].id", context) == "t1"
        assert resolve_reference("steps.ingest.output.tables[1].rows", context) == 10

    def test_exact_expression_type_preservation(self) -> None:
        """Verify exact expression '${...}' preserves native types (dict, list, int)."""
        table_data = [{"col1": 1, "col2": 2}]
        context = {
            "inputs": {"batch_size": 25},
            "steps": {"extract": {"output": {"tables": table_data}}},
        }

        res_tables = resolve_parameter_value("${steps.extract.output.tables}", context)
        assert res_tables == table_data
        assert isinstance(res_tables, list)

        res_batch = resolve_parameter_value("${inputs.batch_size}", context)
        assert res_batch == 25
        assert isinstance(res_batch, int)

    def test_embedded_expression_string_interpolation(self) -> None:
        """Verify embedded ${...} inside string text performs clean string interpolation."""
        context = {
            "inputs": {"export_format": "json"},
            "steps": {"ingest": {"output": {"document_id": "doc_456"}}},
        }

        template = (
            "data/artifacts/summary_${steps.ingest.output.document_id}.${inputs.export_format}"
        )
        resolved = resolve_parameter_value(template, context)
        assert resolved == "data/artifacts/summary_doc_456.json"

    def test_nested_structure_parameter_resolution(self) -> None:
        """Verify recursively resolving dictionaries and lists containing expressions."""
        context = {
            "inputs": {"title": "Q3 Report"},
            "steps": {"ingest": {"output": {"document_id": "doc_101"}}},
        }

        params = {
            "output_path": "out.json",
            "report_data": {
                "title": "${inputs.title}",
                "doc_id": "${steps.ingest.output.document_id}",
                "tags": ["report", "${inputs.title}"],
            },
        }

        resolved = resolve_step_parameters(params, context)
        assert resolved["output_path"] == "out.json"
        assert resolved["report_data"]["title"] == "Q3 Report"
        assert resolved["report_data"]["doc_id"] == "doc_101"
        assert resolved["report_data"]["tags"] == ["report", "Q3 Report"]

    def test_unauthorized_root_rejected(self) -> None:
        """Verify expression starting with unauthorized root raises ParameterBindingError."""
        context: dict[str, Any] = {"inputs": {}, "steps": {}}

        with pytest.raises(ParameterBindingError, match="Invalid expression root"):
            resolve_reference("env.PATH", context)

        with pytest.raises(ParameterBindingError, match="Invalid expression root"):
            resolve_reference("os.environ.SECRET", context)

    def test_prohibited_identifiers_rejected(self) -> None:
        """Verify expressions with dunder or security-sensitive identifiers are blocked."""
        context: dict[str, Any] = {"inputs": {}, "steps": {}}

        with pytest.raises(ParameterBindingError, match="Security violation"):
            resolve_reference("inputs.__class__", context)

        with pytest.raises(ParameterBindingError, match="Security violation"):
            resolve_reference("steps.ingest.output.__builtins__", context)

    def test_missing_field_raises_clear_error(self) -> None:
        """Verify missing field in context raises informative ParameterBindingError."""
        context = {"inputs": {"path": "test.pdf"}, "steps": {}}

        with pytest.raises(ParameterBindingError, match="Field 'nonexistent' not found"):
            resolve_reference("inputs.nonexistent", context)

        with pytest.raises(ParameterBindingError, match="Step 'extract' has not executed"):
            resolve_reference("steps.extract.output.data", context)

    def test_extract_expression_references(self) -> None:
        """Verify extract_expression_references discovers all referenced paths."""
        data = {
            "path": "${inputs.doc_path}",
            "meta": {
                "id": "${steps.ingest.output.id}",
                "desc": "File: ${inputs.doc_path} with id ${steps.ingest.output.id}",
            },
        }
        refs = extract_expression_references(data)
        assert refs == {"inputs.doc_path", "steps.ingest.output.id"}

    def test_missing_root_category_in_context(self) -> None:
        """Verify missing root category (inputs/steps) raises ParameterBindingError."""
        with pytest.raises(ParameterBindingError, match="Root category 'inputs' missing"):
            resolve_reference("inputs.path", {})

    def test_malformed_step_reference(self) -> None:
        """Verify step reference not following steps.<step>.output raises ParameterBindingError."""
        context: dict[str, Any] = {"steps": {"s1": {"output": {}}}}
        with pytest.raises(ParameterBindingError, match="Malformed step reference"):
            resolve_reference("steps.s1", context)

        with pytest.raises(ParameterBindingError, match="Malformed step reference"):
            resolve_reference("steps.s1.invalid_key", context)

    def test_index_out_of_range(self) -> None:
        """Verify out-of-range indexing raises ParameterBindingError."""
        context = {"inputs": {"items": [1, 2]}}
        with pytest.raises(ParameterBindingError, match="Index out of range"):
            resolve_reference("inputs.items[99]", context)

    def test_index_non_sequence(self) -> None:
        """Verify indexing non-sequence raises ParameterBindingError."""
        context = {"inputs": {"num": 42}}
        with pytest.raises(ParameterBindingError, match="Cannot apply integer index"):
            resolve_reference("inputs.num[0]", context)

    def test_attribute_traversal_on_object(self) -> None:
        """Verify attribute traversal works on objects with fields and blocks private fields."""

        class Dummy:
            attr = "hello"
            _private = "secret"

        context = {"inputs": {"obj": Dummy()}}
        assert resolve_reference("inputs.obj.attr", context) == "hello"

        with pytest.raises(ParameterBindingError, match="Cannot traverse key"):
            resolve_reference("inputs.obj._private", context)

    def test_embedded_expression_none_replacement(self) -> None:
        """Verify embedded expression resolving to None replaces with empty string."""
        context = {"inputs": {"none_val": None}}
        res = resolve_parameter_value("val_${inputs.none_val}_end", context)
        assert res == "val__end"

    def test_tuple_parameter_resolution(self) -> None:
        """Verify tuples containing expressions resolve correctly with native type preservation."""
        context = {"inputs": {"x": 10, "y": 20}}
        res = resolve_parameter_value(("${inputs.x}", "${inputs.y}"), context)
        assert res == (10, 20)
