"""Unit Tests for the DocAgent Unified Capability Catalog (Milestone 2F.1)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from docagent.agent_governance.autonomy import AutonomyLevel
from docagent.capabilities import (
    CapabilityCandidate,
    CapabilityCatalog,
    CapabilityCategory,
    CapabilityDescriptor,
    CapabilityFilter,
    CapabilityNotFoundError,
    CapabilityQuery,
    DuplicateCapabilityError,
    ParameterBindingResult,
    resolve_json_schema,
    validate_parameters_against_schema,
)


def _make_dummy_descriptor(
    cid: str = "test_capability",
    name: str = "Test Capability",
    version: str = "1.0.0",
    category: CapabilityCategory = CapabilityCategory.DOCUMENT_TOOL,
    autonomy_level: AutonomyLevel = AutonomyLevel.LEVEL_1,
    enabled: bool = True,
    supported_formats: list[str] | None = None,
    applicability: list[str] | None = None,
    required_inputs: list[str] | None = None,
    prerequisites: list[str] | None = None,
) -> CapabilityDescriptor:
    input_props = {req: {"type": "string"} for req in (required_inputs or ["input_doc"])}
    input_schema = {
        "type": "object",
        "properties": input_props,
        "required": required_inputs or ["input_doc"],
        "additionalProperties": False,
    }
    return CapabilityDescriptor(
        capability_id=cid,
        name=name,
        version=version,
        category=category,
        description="A test capability description",
        purpose="Testing capability contracts",
        applicability=applicability or ["financial", "general"],
        input_schema=input_schema,
        output_schema={"type": "object", "properties": {"result": {"type": "string"}}},
        prerequisites=prerequisites or [],
        dependencies=[],
        supported_formats=supported_formats or ["application/pdf", "pdf"],
        supported_document_types=["invoice", "10-k"],
        required_permissions=[],
        autonomy_level=autonomy_level,
        resource_requirements={"timeout_seconds": 15.0, "max_memory_mb": 256},
        expected_outputs=["result"],
        limitations=["Unit test dummy"],
        failure_modes=["TEST_FAILURE"],
        verification_requirements=["checksum_match"],
        implementation_reference="tests.dummy",
        enabled=enabled,
        metadata={"test_tag": "dummy"},
    )


class TestCapabilityDescriptorValidation:
    """Tests for CapabilityDescriptor schema validation and invariants."""

    def test_valid_descriptor_creation(self) -> None:
        desc = _make_dummy_descriptor()
        assert desc.capability_id == "test_capability"
        assert desc.name == "Test Capability"
        assert desc.version == "1.0.0"
        assert desc.category == CapabilityCategory.DOCUMENT_TOOL
        assert desc.autonomy_level == AutonomyLevel.LEVEL_1
        assert desc.enabled is True

    def test_invalid_capability_id_rejected(self) -> None:
        with pytest.raises(ValidationError, match="invalid characters"):
            _make_dummy_descriptor(cid="invalid id with spaces!")

    def test_invalid_semver_rejected(self) -> None:
        with pytest.raises(ValidationError, match="semver"):
            _make_dummy_descriptor(version="beta-release")

    def test_prohibited_extra_fields_rejected(self) -> None:
        with pytest.raises(ValidationError):
            CapabilityDescriptor(
                capability_id="valid_id",
                name="Valid",
                version="1.0.0",
                category=CapabilityCategory.DOCUMENT_TOOL,
                description="desc",
                unexpected_field="disallowed",  # type: ignore[call-arg]
            )

    def test_descriptor_is_immutable(self) -> None:
        desc = _make_dummy_descriptor()
        with pytest.raises(ValidationError):
            desc.enabled = False


class TestCapabilityCatalogOperations:
    """Tests for CapabilityCatalog registration, lookup, and filtering."""

    def test_empty_catalog_operations(self) -> None:
        catalog = CapabilityCatalog(auto_load_builtins=False)
        assert catalog.count() == 0
        assert catalog.list_descriptors() == []
        assert catalog.list_ids() == []
        assert catalog.has_capability("non_existent") is False
        assert catalog.get_descriptor("non_existent") is None

    def test_register_and_retrieve_descriptor(self) -> None:
        catalog = CapabilityCatalog(auto_load_builtins=False)
        desc = _make_dummy_descriptor(cid="my_tool")
        catalog.register_descriptor(desc)

        assert catalog.count() == 1
        assert catalog.has_capability("my_tool") is True
        retrieved = catalog.get_descriptor("my_tool")
        assert retrieved is not None
        assert retrieved.capability_id == "my_tool"

    def test_duplicate_registration_rejected(self) -> None:
        catalog = CapabilityCatalog(auto_load_builtins=False)
        desc = _make_dummy_descriptor(cid="duplicate_tool")
        catalog.register_descriptor(desc)

        with pytest.raises(DuplicateCapabilityError, match="duplicate_tool"):
            catalog.register_descriptor(desc)

    def test_duplicate_registration_with_overwrite(self) -> None:
        catalog = CapabilityCatalog(auto_load_builtins=False)
        desc1 = _make_dummy_descriptor(cid="overwrite_tool", name="Version 1")
        desc2 = _make_dummy_descriptor(cid="overwrite_tool", name="Version 2")

        catalog.register_descriptor(desc1)
        catalog.register_descriptor(desc2, overwrite=True)

        assert catalog.count() == 1
        retrieved = catalog.get_descriptor("overwrite_tool")
        assert retrieved is not None
        assert retrieved.name == "Version 2"

    def test_get_descriptor_or_raise_throws_on_missing(self) -> None:
        catalog = CapabilityCatalog(auto_load_builtins=False)
        catalog.register_descriptor(_make_dummy_descriptor(cid="present_tool"))

        with pytest.raises(CapabilityNotFoundError, match="absent_tool"):
            catalog.get_descriptor_or_raise("absent_tool")

    def test_list_descriptors_by_category(self) -> None:
        catalog = CapabilityCatalog(auto_load_builtins=False)
        catalog.register_descriptor(
            _make_dummy_descriptor(cid="tool_1", category=CapabilityCategory.DOCUMENT_TOOL)
        )
        catalog.register_descriptor(
            _make_dummy_descriptor(cid="pipeline_1", category=CapabilityCategory.DOCUMENT_PIPELINE)
        )
        catalog.register_descriptor(
            _make_dummy_descriptor(cid="recipe_1", category=CapabilityCategory.TASK_RECIPE)
        )

        assert catalog.count() == 3
        assert len(catalog.list_descriptors(CapabilityCategory.DOCUMENT_TOOL)) == 1
        assert len(catalog.list_descriptors(CapabilityCategory.DOCUMENT_PIPELINE)) == 1
        assert len(catalog.list_descriptors(CapabilityCategory.TASK_RECIPE)) == 1
        assert len(catalog.list_descriptors(CapabilityCategory.MODEL)) == 0


class TestProgressiveDiscovery:
    """Tests for Progressive Discovery Stages A, B, and C."""

    @pytest.fixture
    def populated_catalog(self) -> CapabilityCatalog:
        cat = CapabilityCatalog(auto_load_builtins=False)
        cat.register_descriptor(
            _make_dummy_descriptor(
                cid="extract_tables",
                name="Extract Tables Tool",
                category=CapabilityCategory.DOCUMENT_TOOL,
                applicability=["financial", "corporate"],
                supported_formats=["application/pdf", "pdf"],
                required_inputs=["pdf_path"],
            )
        )
        cat.register_descriptor(
            _make_dummy_descriptor(
                cid="classify_contract",
                name="Classify Contract Legal",
                category=CapabilityCategory.DOCUMENT_TOOL,
                applicability=["legal"],
                supported_formats=["text/plain"],
                required_inputs=["text"],
            )
        )
        cat.register_descriptor(
            _make_dummy_descriptor(
                cid="disabled_tool",
                name="Disabled Tool",
                enabled=False,
            )
        )
        cat.register_descriptor(
            _make_dummy_descriptor(
                cid="consequential_action",
                name="Level 3 Action",
                autonomy_level=AutonomyLevel.LEVEL_3,
            )
        )
        return cat

    def test_stage_a_coarse_discovery_filtering(self, populated_catalog: CapabilityCatalog) -> None:
        query = CapabilityQuery(domain="financial", format="pdf")
        candidates = populated_catalog.discover(query)

        candidate_ids = [c.capability_id for c in candidates]
        assert "extract_tables" in candidate_ids
        assert "classify_contract" not in candidate_ids  # legal / text/plain only
        assert "disabled_tool" not in candidate_ids  # disabled
        assert "consequential_action" not in candidate_ids  # exceeds default Level 2 max

    def test_stage_a_returns_concise_candidate_objects(
        self, populated_catalog: CapabilityCatalog
    ) -> None:
        query = CapabilityQuery(domain="financial")
        candidates = populated_catalog.discover(query)
        assert len(candidates) >= 1
        cand = candidates[0]
        assert isinstance(cand, CapabilityCandidate)
        assert hasattr(cand, "capability_id")
        assert hasattr(cand, "suitability_reason")
        assert cand.relevance_score > 0.0

    def test_stage_b_resolve_schemas(self, populated_catalog: CapabilityCatalog) -> None:
        schemas = populated_catalog.resolve_schemas(["extract_tables"])
        assert "extract_tables" in schemas
        desc = schemas["extract_tables"]
        assert desc.capability_id == "extract_tables"
        assert "pdf_path" in desc.input_schema["properties"]

    def test_stage_b_resolve_schema_single(self, populated_catalog: CapabilityCatalog) -> None:
        desc = populated_catalog.resolve_schema("extract_tables")
        assert desc.capability_id == "extract_tables"

    def test_stage_b_fails_on_missing_id(self, populated_catalog: CapabilityCatalog) -> None:
        with pytest.raises(CapabilityNotFoundError):
            populated_catalog.resolve_schemas(["extract_tables", "ghost_tool"])

    def test_stage_c_parameter_binding_success(self, populated_catalog: CapabilityCatalog) -> None:
        res = populated_catalog.bind_parameters("extract_tables", {"pdf_path": "report.pdf"})
        assert isinstance(res, ParameterBindingResult)
        assert res.is_valid is True
        assert res.bound_parameters == {"pdf_path": "report.pdf"}
        assert len(res.validation_errors) == 0

    def test_stage_c_parameter_binding_missing_required(
        self, populated_catalog: CapabilityCatalog
    ) -> None:
        res = populated_catalog.bind_parameters("extract_tables", {})
        assert res.is_valid is False
        assert "pdf_path" in res.missing_required
        assert len(res.validation_errors) > 0

    def test_stage_c_parameter_binding_strict_unknown(
        self, populated_catalog: CapabilityCatalog
    ) -> None:
        res = populated_catalog.bind_parameters(
            "extract_tables",
            {"pdf_path": "report.pdf", "unrecognized_key": "val"},
            strict_unknown=True,
        )
        assert res.is_valid is False
        assert "unrecognized_key" in res.unknown_parameters


class TestGovernanceReadinessCheck:
    """Tests for verify_execution_readiness metadata check."""

    def test_ready_capability(self) -> None:
        cat = CapabilityCatalog(auto_load_builtins=False)
        desc = _make_dummy_descriptor(cid="ready_tool", prerequisites=["doc_ingested"])
        cat.register_descriptor(desc)

        is_ready, issues = cat.verify_execution_readiness(
            "ready_tool", task_context={"doc_ingested": True}
        )
        assert is_ready is True
        assert issues == []

    def test_unmet_prerequisites(self) -> None:
        cat = CapabilityCatalog(auto_load_builtins=False)
        desc = _make_dummy_descriptor(cid="gated_tool", prerequisites=["missing_prereq"])
        cat.register_descriptor(desc)

        is_ready, issues = cat.verify_execution_readiness(
            "gated_tool", task_context={"other_key": True}
        )
        assert is_ready is False
        assert any("missing_prereq" in iss for iss in issues)

    def test_level_3_action_rejected_in_initial_poc(self) -> None:
        cat = CapabilityCatalog(auto_load_builtins=False)
        desc = _make_dummy_descriptor(
            cid="consequential",
            autonomy_level=AutonomyLevel.LEVEL_3,
        )
        cat.register_descriptor(desc)

        is_ready, issues = cat.verify_execution_readiness(
            "consequential", max_autonomy_level=AutonomyLevel.LEVEL_3
        )
        assert is_ready is False
        assert any("disabled in initial POC" in iss for iss in issues)


class TestSchemaResolver:
    """Tests for JSON schema resolution utilities."""

    def test_resolve_json_schema_from_pydantic(self) -> None:
        from pydantic import BaseModel, Field

        class SimpleModel(BaseModel):
            path: str = Field(description="File path")
            count: int = 1

        schema = resolve_json_schema(SimpleModel)
        assert schema["type"] == "object"
        assert "path" in schema["properties"]
        assert "count" in schema["properties"]

    def test_resolve_json_schema_from_dict(self) -> None:
        raw = {"type": "object", "properties": {"foo": {"type": "string"}}}
        schema = resolve_json_schema(raw)
        assert schema == raw

    def test_resolve_json_schema_from_none(self) -> None:
        schema = resolve_json_schema(None)
        assert schema["type"] == "object"
        assert schema["properties"] == {}

    def test_validate_parameters_type_checks(self) -> None:
        schema = {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "age": {"type": "integer"},
                "is_active": {"type": "boolean"},
            },
            "required": ["name"],
        }
        valid, errors, missing, unknown = validate_parameters_against_schema(
            {"name": "Alice", "age": 30, "is_active": True}, schema
        )
        assert valid is True

        # Invalid type for age
        valid, errors, missing, unknown = validate_parameters_against_schema(
            {"name": "Alice", "age": "thirty"}, schema
        )
        assert valid is False
        assert any("invalid type" in err for err in errors)

    def test_sanitize_json_serializable_edge_cases(self) -> None:
        from enum import Enum
        from pathlib import Path

        from docagent.capabilities.schema_resolver import sanitize_json_serializable

        class DummyEnum(Enum):
            FOO = "foo_val"

        data = {
            "path": Path("/tmp/test"),
            "enum": DummyEnum.FOO,
            "set": {1, 2, 3},
            "tuple": (4, 5),
            "none": None,
        }
        res = sanitize_json_serializable(data)
        assert res["path"] == "/tmp/test"
        assert res["enum"] == "foo_val"
        assert sorted(res["set"]) == [1, 2, 3]
        assert res["tuple"] == [4, 5]
        assert res["none"] is None
        assert sanitize_json_serializable(None) is None

        # Test non-string required item in schema
        s_weird_req = {
            "type": "object",
            "required": [123, "valid_field"],
            "properties": {"valid_field": {"type": "string"}},
        }
        assert validate_parameters_against_schema({"valid_field": "ok"}, s_weird_req)[0] is True

    def test_validate_parameters_non_dict_rejected(self) -> None:
        valid, errors, _, _ = validate_parameters_against_schema("not-a-dict", {})  # type: ignore[arg-type]
        assert valid is False
        assert any("must be a dictionary" in err for err in errors)

    def test_validate_parameters_all_primitive_types(self) -> None:
        schema = {
            "type": "object",
            "properties": {
                "num": {"type": "number"},
                "arr": {"type": "array"},
                "obj": {"type": "object"},
                "nul": {"type": "null"},
            },
        }
        valid, errors, _, _ = validate_parameters_against_schema(
            {"num": 3.14, "arr": [1, 2], "obj": {"k": "v"}, "nul": None},
            schema,
        )
        assert valid is True

        # Invalid number type
        valid, errors, _, _ = validate_parameters_against_schema({"num": "not_a_num"}, schema)
        assert valid is False

    def test_validate_parameters_enum_constraints(self) -> None:
        schema = {
            "type": "object",
            "properties": {
                "format": {"type": "string", "enum": ["pdf", "xlsx", "csv"]},
            },
        }
        valid, errors, _, _ = validate_parameters_against_schema({"format": "xlsx"}, schema)
        assert valid is True

        valid, errors, _, _ = validate_parameters_against_schema({"format": "exe"}, schema)
        assert valid is False
        assert any("not in allowed enum values" in err for err in errors)

    def test_validate_parameters_numeric_boundaries(self) -> None:
        schema = {
            "type": "object",
            "properties": {
                "score": {
                    "type": "number",
                    "minimum": 0.0,
                    "maximum": 100.0,
                    "exclusiveMinimum": -0.01,
                    "exclusiveMaximum": 100.01,
                },
            },
        }
        assert validate_parameters_against_schema({"score": 50.0}, schema)[0] is True
        assert validate_parameters_against_schema({"score": -1.0}, schema)[0] is False
        assert validate_parameters_against_schema({"score": 105.0}, schema)[0] is False

        # Exclusive boundaries check
        ex_schema = {
            "type": "object",
            "properties": {
                "val": {"type": "integer", "exclusiveMinimum": 10, "exclusiveMaximum": 20},
            },
        }
        assert validate_parameters_against_schema({"val": 15}, ex_schema)[0] is True
        assert validate_parameters_against_schema({"val": 10}, ex_schema)[0] is False
        assert validate_parameters_against_schema({"val": 20}, ex_schema)[0] is False

    def test_validate_parameters_string_and_array_constraints(self) -> None:
        schema = {
            "type": "object",
            "properties": {
                "code": {"type": "string", "minLength": 2, "maxLength": 5, "pattern": r"^[A-Z]+$"},
                "tags": {
                    "type": "array",
                    "minItems": 1,
                    "maxItems": 3,
                    "items": {"type": "string"},
                },
            },
        }
        assert (
            validate_parameters_against_schema({"code": "ABC", "tags": ["tag1", "tag2"]}, schema)[0]
            is True
        )
        # String length too short
        assert (
            validate_parameters_against_schema({"code": "A", "tags": ["tag1"]}, schema)[0] is False
        )
        # String pattern mismatch
        assert (
            validate_parameters_against_schema({"code": "abc", "tags": ["tag1"]}, schema)[0]
            is False
        )
        # Array empty (minItems 1)
        assert validate_parameters_against_schema({"code": "ABC", "tags": []}, schema)[0] is False
        # Array item wrong type
        assert (
            validate_parameters_against_schema({"code": "ABC", "tags": [123]}, schema)[0] is False
        )

    def test_validate_parameters_nested_object_constraints(self) -> None:
        schema = {
            "type": "object",
            "properties": {
                "config": {
                    "type": "object",
                    "properties": {
                        "host": {"type": "string"},
                        "port": {"type": "integer", "minimum": 1, "maximum": 65535},
                    },
                    "required": ["host", "port"],
                },
            },
        }
        assert (
            validate_parameters_against_schema(
                {"config": {"host": "localhost", "port": 8080}}, schema
            )[0]
            is True
        )
        # Missing required in nested object
        assert (
            validate_parameters_against_schema({"config": {"host": "localhost"}}, schema)[0]
            is False
        )
        # Invalid nested type
        assert (
            validate_parameters_against_schema(
                {"config": {"host": "localhost", "port": "eighty"}}, schema
            )[0]
            is False
        )

    def test_validate_parameters_nullable_handling(self) -> None:
        # Non-nullable string
        schema_strict = {
            "type": "object",
            "properties": {"note": {"type": "string"}},
        }
        valid, errors, _, _ = validate_parameters_against_schema({"note": None}, schema_strict)
        assert valid is False
        assert any("cannot be null" in err for err in errors)

        # Nullable string
        schema_nullable = {
            "type": "object",
            "properties": {"note": {"type": ["string", "null"]}},
        }
        assert validate_parameters_against_schema({"note": None}, schema_nullable)[0] is True

    def test_validate_parameters_unsupported_keywords(self) -> None:
        schema = {
            "type": "object",
            "properties": {
                "field": {"type": "string", "$ref": "#/definitions/SomeType"},
            },
        }
        # Tolerant mode (default) does not fail solely on unrecognized keyword
        assert validate_parameters_against_schema({"field": "val"}, schema)[0] is True

        # Strict mode flags unsupported validation keyword
        valid, errors, _, _ = validate_parameters_against_schema(
            {"field": "val"}, schema, strict_unsupported=True
        )
        assert valid is False
        assert any("unsupported" in err for err in errors)

    def test_schema_resolver_comprehensive_edge_cases(self) -> None:
        from pydantic import BaseModel as PyBaseModel

        class DummyModel(PyBaseModel):
            title: str
            count: int = 1

        # Test BaseModel instance passed to resolve_json_schema
        inst = DummyModel(title="test")
        schema1 = resolve_json_schema(inst)
        assert "title" in schema1["properties"]

        # Test non-Pydantic, non-dict object
        schema2 = resolve_json_schema(42)
        assert schema2["type"] == "object"

        # Test simple key-value description dict wrapped as schema
        schema3 = resolve_json_schema({"query": "Search query text"})
        assert "query" in schema3["properties"]

        # Test maxLength violation
        s_len = {"type": "object", "properties": {"s": {"type": "string", "maxLength": 3}}}
        assert validate_parameters_against_schema({"s": "toolong"}, s_len)[0] is False

        # Test maxItems violation
        s_arr = {"type": "object", "properties": {"a": {"type": "array", "maxItems": 2}}}
        assert validate_parameters_against_schema({"a": [1, 2, 3]}, s_arr)[0] is False

        # Test invalid regex pattern in schema
        s_pat = {"type": "object", "properties": {"p": {"type": "string", "pattern": "["}}}
        valid, errs, _, _ = validate_parameters_against_schema({"p": "abc"}, s_pat)
        assert valid is False
        assert any("Invalid regex pattern" in e for e in errs)

        # Test top-level unsupported keyword with strict_unsupported
        s_top = {
            "type": "object",
            "properties": {},
            "$schema": "http://json-schema.org/draft-07/schema#",
        }
        valid, errs, _, _ = validate_parameters_against_schema({}, s_top, strict_unsupported=True)
        assert valid is False
        assert any("unsupported" in e for e in errs)

    def test_validate_parameters_malformed_schemas(self) -> None:
        assert validate_parameters_against_schema({"k": "v"}, "not-a-dict")[0] is False  # type: ignore[arg-type]


class TestCapabilityFiltersExtended:
    """Extended coverage for filtering branches."""

    def test_filter_format_unsupported(self) -> None:
        desc = _make_dummy_descriptor(supported_formats=["application/pdf"])
        query = CapabilityQuery(format="image/png")
        match, reason, score = CapabilityFilter.evaluate(desc, query)
        assert match is False
        assert "not supported" in reason

    def test_filter_document_type_matching(self) -> None:
        desc = _make_dummy_descriptor()  # has supported_document_types = ['invoice', '10-k']
        query_match = CapabilityQuery(document_type="invoice")
        match, reason, score = CapabilityFilter.evaluate(desc, query_match)
        assert match is True

        query_unsupported = CapabilityQuery(document_type="prescription")
        match, reason, score = CapabilityFilter.evaluate(desc, query_unsupported)
        assert match is False
        assert "not in supported types" in reason

    def test_filter_domain_not_covered(self) -> None:
        desc = _make_dummy_descriptor(applicability=["financial"])
        query = CapabilityQuery(domain="medical")
        match, reason, score = CapabilityFilter.evaluate(desc, query)
        assert match is False
        assert "not covered by applicability" in reason

    def test_filter_category_mismatch(self) -> None:
        desc = _make_dummy_descriptor(category=CapabilityCategory.DOCUMENT_TOOL)
        query = CapabilityQuery(category=CapabilityCategory.DOCUMENT_PIPELINE)
        match, reason, score = CapabilityFilter.evaluate(desc, query)
        assert match is False
        assert "Category mismatch" in reason

    def test_filter_objective_overlap(self) -> None:
        desc = _make_dummy_descriptor(name="Balance Sheet Ingestion Tool")
        query = CapabilityQuery(objective="Ingestion of Balance Sheet")
        match, reason, score = CapabilityFilter.evaluate(desc, query)
        assert match is True
        assert "Keywords matched" in reason
        assert score > 0.5


class TestExceptionsCoverage:
    """Tests covering custom exception constructors and formats."""

    def test_exception_details(self) -> None:
        from docagent.capabilities.exceptions import (
            CapabilityCatalogError,
            IncompatibleCapabilityError,
            ParameterBindingError,
            PrerequisiteNotMetError,
        )

        base_err = CapabilityCatalogError("base message", code="BASE", details={"k": "v"})
        assert base_err.code == "BASE"

        param_err = ParameterBindingError("tool_x", "failed", missing=["param_a"])
        assert "tool_x" in str(param_err)
        assert param_err.details["missing_parameters"] == ["param_a"]

        prereq_err = PrerequisiteNotMetError("tool_x", ["prereq_a"])
        assert "prereq_a" in str(prereq_err)

        incomp_err = IncompatibleCapabilityError("tool_x", "format not supported")
        assert "format not supported" in str(incomp_err)
