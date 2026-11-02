"""Integration Tests for Unified Capability Catalog Discovery and Subsystem Bridges."""

from __future__ import annotations

from pathlib import Path

import pytest

from docagent.agent_governance.autonomy import AutonomyLevel
from docagent.capabilities import (
    CapabilityCatalog,
    CapabilityCategory,
    CapabilityQuery,
)

EXPECTED_16_DOCUMENT_TOOLS = [
    "ingest_document",
    "identify_file_format",
    "inspect_pdf",
    "parse_digital_pdf",
    "extract_document",
    "classify_document",
    "identify_sections",
    "extract_entities_and_values",
    "extract_table_data",
    "construct_canonical_document",
    "validate_canonical_document",
    "transform_document",
    "generate_report",
    "validate_report_deliverable",
    "export_report",
    "render_pdf_page",
]

EXPECTED_4_PIPELINES = [
    "document_analysis_pipeline",
    "pdf_extraction_pipeline",
    "scanned_document_pipeline",
    "standard_document_pipeline",
]

EXPECTED_8_RECIPES = [
    "compare_documents_structurally",
    "export_structured_findings",
    "extract_document_text",
    "extract_tables_and_values",
    "generate_analytical_report",
    "generate_extraction_report",
    "identify_type_and_sections",
    "summarise_document",
]


class TestCapabilityCatalogIntegration:
    """Verifies end-to-end reflection over tools, pipelines, recipes, and model references."""

    @pytest.fixture(scope="class")
    @classmethod
    def catalog(cls) -> CapabilityCatalog:
        return CapabilityCatalog(auto_load_builtins=True)

    def test_all_16_document_intelligence_tools_discovered(
        self, catalog: CapabilityCatalog
    ) -> None:
        tool_descriptors = catalog.list_descriptors(CapabilityCategory.DOCUMENT_TOOL)
        discovered_ids = {d.capability_id for d in tool_descriptors}

        for expected_tool in EXPECTED_16_DOCUMENT_TOOLS:
            assert expected_tool in discovered_ids, (
                f"Expected tool '{expected_tool}' missing from catalog"
            )

    def test_all_4_document_pipelines_discovered(self, catalog: CapabilityCatalog) -> None:
        pipeline_descriptors = catalog.list_descriptors(CapabilityCategory.DOCUMENT_PIPELINE)
        discovered_ids = {d.capability_id for d in pipeline_descriptors}

        assert len(discovered_ids) >= 4
        for expected_pipe in EXPECTED_4_PIPELINES:
            assert expected_pipe in discovered_ids, (
                f"Expected pipeline '{expected_pipe}' missing from catalog"
            )

    def test_all_8_task_recipes_discovered(self, catalog: CapabilityCatalog) -> None:
        recipe_descriptors = catalog.list_descriptors(CapabilityCategory.TASK_RECIPE)
        discovered_ids = {d.capability_id for d in recipe_descriptors}

        assert len(discovered_ids) >= 8
        for expected_recipe in EXPECTED_8_RECIPES:
            assert expected_recipe in discovered_ids, (
                f"Expected recipe '{expected_recipe}' missing from catalog"
            )

    def test_model_capabilities_reflected_as_read_only_references(
        self, catalog: CapabilityCatalog
    ) -> None:
        model_descriptors = catalog.list_descriptors(CapabilityCategory.MODEL)
        assert len(model_descriptors) >= 8

        model_ids = {d.capability_id for d in model_descriptors}
        assert "model:general_reasoning" in model_ids
        assert "model:structured_extraction" in model_ids
        assert "model:classification" in model_ids

        # Verify implementation reference points to ModelGateway, not an executor
        gen_reasoning = catalog.get_descriptor("model:general_reasoning")
        assert gen_reasoning is not None
        assert "ModelGateway" in gen_reasoning.implementation_reference

    def test_discovery_does_not_execute_capabilities(
        self, catalog: CapabilityCatalog, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Verify that discovery, schema resolution, and parameter binding never execute tools."""
        from docagent.document_intelligence.tools.extract_tables_tool import ExtractTableDataTool

        def forbidden_execute(*args, **kwargs):  # type: ignore[no-untyped-def]
            raise RuntimeError("CRITICAL: Tool execution was triggered during discovery!")

        monkeypatch.setattr(ExtractTableDataTool, "execute", forbidden_execute)

        # Stage A
        candidates = catalog.discover(CapabilityQuery(operations=["extract_table_data"]))
        assert len(candidates) >= 1

        # Stage B
        resolved = catalog.resolve_schemas(["extract_table_data"])
        assert "extract_table_data" in resolved

        # Stage C
        binding = catalog.bind_parameters(
            "extract_table_data", {"pdf_path": "test.pdf", "page_number": 1}
        )
        assert binding.is_valid is True

    def test_catalog_never_bypasses_permission_broker(self, catalog: CapabilityCatalog) -> None:
        """Verify catalog descriptors declare permissions but have no execution dispatch methods."""
        for desc in catalog.list_descriptors():
            # Descriptors are immutable pure data models
            assert not hasattr(desc, "execute")
            assert not hasattr(desc, "run")
            assert not hasattr(desc, "invoke")

        # Catalog class itself does not have execute methods
        assert not hasattr(catalog, "execute_tool")
        assert not hasattr(catalog, "execute_pipeline")
        assert not hasattr(catalog, "invoke")

    def test_load_external_custom_capabilities_yaml(self) -> None:
        custom_yaml = Path("config/capabilities/custom_capabilities.yaml")
        if not custom_yaml.exists():
            pytest.skip("custom_capabilities.yaml not present")

        cat = CapabilityCatalog(auto_load_builtins=False)
        loaded = cat.load_from_yaml(custom_yaml)
        assert loaded >= 1
        assert cat.has_capability("custom_balance_sheet_analyzer") is True

        desc = cat.get_descriptor("custom_balance_sheet_analyzer")
        assert desc is not None
        assert desc.autonomy_level == AutonomyLevel.LEVEL_1
        assert "balance_sheet" in desc.supported_document_types

    def test_progressive_discovery_end_to_end_flow(self, catalog: CapabilityCatalog) -> None:
        # User wants to extract financial tables from a PDF
        query = CapabilityQuery(
            domain="financial",
            format="pdf",
            operations=["extract_table_data"],
            max_autonomy_level=AutonomyLevel.LEVEL_2,
        )
        candidates = catalog.discover(query)
        assert len(candidates) > 0

        # Top candidate should be extract_table_data with score 1.0
        top = candidates[0]
        assert top.capability_id == "extract_table_data"
        assert top.relevance_score == 1.0

        # Resolve schema
        schema_desc = catalog.resolve_schema(top.capability_id)
        assert schema_desc.input_schema["type"] == "object"

        # Bind parameters
        valid_binding = catalog.bind_parameters(
            top.capability_id, {"pdf_path": "data/raw/report.pdf"}
        )
        assert valid_binding.is_valid is True
