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

        # Exact reconciliation: exactly the 16 Phase 2 document tools
        assert len(discovered_ids) == 16, f"Expected exactly 16 tools, found {len(discovered_ids)}"
        assert discovered_ids == set(EXPECTED_16_DOCUMENT_TOOLS)

        # Prohibited shell command must NEVER be in document tools
        assert "execute_shell_command" not in discovered_ids

    def test_all_4_document_pipelines_discovered(self, catalog: CapabilityCatalog) -> None:
        pipeline_descriptors = catalog.list_descriptors(CapabilityCategory.DOCUMENT_PIPELINE)
        discovered_ids = {d.capability_id for d in pipeline_descriptors}

        assert len(discovered_ids) == 4
        assert discovered_ids == set(EXPECTED_4_PIPELINES)

    def test_all_8_task_recipes_discovered(self, catalog: CapabilityCatalog) -> None:
        recipe_descriptors = catalog.list_descriptors(CapabilityCategory.TASK_RECIPE)
        discovered_ids = {d.capability_id for d in recipe_descriptors}

        assert len(discovered_ids) == 8
        assert discovered_ids == set(EXPECTED_8_RECIPES)

    def test_exact_total_inventory_reconciliation(self, catalog: CapabilityCatalog) -> None:
        """Verify the exact total inventory of 37 capabilities across all categories."""
        assert catalog.count() == 37

    def test_recipe_autonomy_levels_reconciled(self, catalog: CapabilityCatalog) -> None:
        """Verify export recipes are Level 2 and analytical recipes are Level 1."""
        export_recipes = [
            "export_structured_findings",
            "compare_documents_structurally",
            "generate_analytical_report",
            "generate_extraction_report",
            "summarise_document",
        ]
        for r_id in export_recipes:
            desc = catalog.get_descriptor(r_id)
            assert desc is not None
            assert desc.autonomy_level == AutonomyLevel.LEVEL_2, (
                f"Recipe '{r_id}' should be Level 2"
            )

        analytical_recipes = [
            "extract_document_text",
            "extract_tables_and_values",
            "identify_type_and_sections",
        ]
        for r_id in analytical_recipes:
            desc = catalog.get_descriptor(r_id)
            assert desc is not None
            assert desc.autonomy_level == AutonomyLevel.LEVEL_1, (
                f"Recipe '{r_id}' should be Level 1"
            )

    def test_pipeline_constituent_stages_and_tools_reconciled(
        self, catalog: CapabilityCatalog
    ) -> None:
        """Verify pipeline descriptors reflect their stages and tool dependencies."""
        std_pipe = catalog.get_descriptor("standard_document_pipeline")
        assert std_pipe is not None
        assert "ingest_document" in std_pipe.dependencies
        assert "parse_digital_pdf" in std_pipe.dependencies
        assert "construct_canonical_document" in std_pipe.dependencies

        analysis_pipe = catalog.get_descriptor("document_analysis_pipeline")
        assert analysis_pipe is not None
        assert "export_report" in analysis_pipe.dependencies
        assert "generate_report" in analysis_pipe.dependencies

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
