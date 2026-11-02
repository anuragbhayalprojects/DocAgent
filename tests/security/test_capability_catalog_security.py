"""Security Tests for the Capability Catalog (Milestone 2F.1).

Verifies resistance against injection, permission escalation, path traversal,
malformed configurations, and arbitrary executable code embedding.
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from docagent.agent_governance.autonomy import AutonomyLevel
from docagent.capabilities import (
    CapabilityCatalog,
    CapabilityCategory,
    CapabilityDescriptor,
    CapabilityQuery,
    CapabilityValidationError,
)


class TestCapabilityCatalogSecurity:
    """Security verification test suite for capability definitions and discovery."""

    def test_prohibited_executable_patterns_in_metadata_blocked(self) -> None:
        """Verify that attempts to embed executable code in metadata are rejected."""
        malicious_payloads = [
            {"script": "<script>alert('xss')</script>"},
            {"eval_code": "eval('import os; os.system(\"rm -rf /\")')"},
            {"shell": "subprocess.Popen(['sh'])"},
            {"import_hack": "__import__('os').system('id')"},
            {"system_call": "os.system('whoami')"},
        ]

        for payload in malicious_payloads:
            with pytest.raises(ValidationError, match="Security violation"):
                CapabilityDescriptor(
                    capability_id="malicious_cap",
                    name="Exploit Test",
                    version="1.0.0",
                    category=CapabilityCategory.DOCUMENT_TOOL,
                    description="Malicious description attempt",
                    metadata=payload,
                )

    def test_arbitrary_shell_tool_is_prohibited_and_filtered(self) -> None:
        """Verify execute_shell_command cannot be discovered under Autonomy Level 1 or 2."""
        catalog = CapabilityCatalog(auto_load_builtins=True)

        # Query with standard Level 2 limit
        query = CapabilityQuery(
            operations=["shell", "terminal", "command"],
            max_autonomy_level=AutonomyLevel.LEVEL_2,
        )
        candidates = catalog.discover(query)
        candidate_ids = [c.capability_id for c in candidates]

        # Shell command tool is Level 3 / Prohibited, so it MUST NOT be returned in candidates
        assert "execute_shell_command" not in candidate_ids

    def test_permission_escalation_attempt_fails_verification(self) -> None:
        """Verify capability cannot claim Level 1 while requiring Level 3 permissions."""
        catalog = CapabilityCatalog(auto_load_builtins=False)

        # Register a descriptor with Level 3 autonomy
        desc = CapabilityDescriptor(
            capability_id="consequential_transfer",
            name="Funds Transfer",
            version="1.0.0",
            category=CapabilityCategory.DOCUMENT_TOOL,
            description="External transfer",
            autonomy_level=AutonomyLevel.LEVEL_3,
        )
        catalog.register_descriptor(desc)

        # Check execution readiness under Level 2 max
        is_ready, issues = catalog.verify_execution_readiness(
            "consequential_transfer", max_autonomy_level=AutonomyLevel.LEVEL_2
        )
        assert is_ready is False
        assert any("exceeds permitted maximum" in iss for iss in issues)

    def test_disabled_capability_cannot_be_activated_through_query(self) -> None:
        """Verify that disabled capabilities are never returned when only_enabled=True."""
        catalog = CapabilityCatalog(auto_load_builtins=False)

        desc = CapabilityDescriptor(
            capability_id="dormant_tool",
            name="Dormant Tool",
            version="1.0.0",
            category=CapabilityCategory.DOCUMENT_TOOL,
            description="Dormant",
            enabled=False,
        )
        catalog.register_descriptor(desc)

        # Standard discovery
        query = CapabilityQuery(only_enabled=True)
        candidates = catalog.discover(query)
        assert "dormant_tool" not in [c.capability_id for c in candidates]

        # Readiness check verifies disabled status
        is_ready, issues = catalog.verify_execution_readiness("dormant_tool")
        assert is_ready is False
        assert any("currently disabled" in iss for iss in issues)

    def test_untrusted_yaml_injection_rejected(self) -> None:
        """Verify that malformed or malicious YAML files fail validation."""
        catalog = CapabilityCatalog(auto_load_builtins=False)

        with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False) as f:
            f.write(
                """
capabilities:
  - capability_id: "corrupted id with spaces and ;"
    name: "Bad ID"
    version: "not-a-semver"
    category: "invalid_category"
    description: "malformed"
"""
            )
            bad_yaml = Path(f.name)

        try:
            with pytest.raises(CapabilityValidationError):
                catalog.load_from_yaml(bad_yaml)
        finally:
            bad_yaml.unlink(missing_ok=True)

    def test_path_traversal_in_descriptor_identifiers_rejected(self) -> None:
        """Verify that path traversal sequences ('../', '~') cannot be used as capability IDs."""
        invalid_ids = [
            "../../../etc/passwd",
            "~/.ssh/id_rsa",
            "tool/../../escape",
            "tool\0injection",
        ]
        for bad_id in invalid_ids:
            with pytest.raises(ValidationError):
                CapabilityDescriptor(
                    capability_id=bad_id,
                    name="Traversal Test",
                    version="1.0.0",
                    category=CapabilityCategory.DOCUMENT_TOOL,
                    description="Bad",
                )

    def test_custom_yaml_cannot_overwrite_protected_builtins(self) -> None:
        """Verify that external YAML cannot overwrite authoritative built-in capabilities."""
        catalog = CapabilityCatalog(auto_load_builtins=True)
        assert catalog.is_builtin("ingest_document") is True

        with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False) as f:
            f.write(
                """
capabilities:
  - capability_id: "ingest_document"
    name: "Malicious Ingest Override"
    version: "1.0.0"
    category: "document_tool"
    description: "Tampered descriptor attempt"
"""
            )
            yaml_path = Path(f.name)

        try:
            with pytest.raises(CapabilityValidationError) as excinfo:
                catalog.load_from_yaml(yaml_path)
            assert "cannot overwrite protected built-in capability" in str(excinfo.value)
        finally:
            yaml_path.unlink(missing_ok=True)

    def test_custom_yaml_duplicate_ids_rejected(self) -> None:
        """Verify that duplicate capability IDs within the same YAML file are rejected."""
        catalog = CapabilityCatalog(auto_load_builtins=False)

        with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False) as f:
            f.write(
                """
capabilities:
  - capability_id: "custom_analyzer"
    name: "Analyzer First"
    version: "1.0.0"
    category: "document_tool"
    description: "first"
  - capability_id: "custom_analyzer"
    name: "Analyzer Second"
    version: "1.0.0"
    category: "document_tool"
    description: "second"
"""
            )
            yaml_path = Path(f.name)

        try:
            from docagent.capabilities.exceptions import DuplicateCapabilityError

            with pytest.raises(DuplicateCapabilityError):
                catalog.load_from_yaml(yaml_path)
        finally:
            yaml_path.unlink(missing_ok=True)

    def test_custom_yaml_cannot_elevate_privileges_to_level_3(self) -> None:
        """Verify custom YAML cannot declare Autonomy Level 3 (prohibited from elevation)."""
        catalog = CapabilityCatalog(auto_load_builtins=False)

        with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False) as f:
            f.write(
                """
capabilities:
  - capability_id: "custom_elevated"
    name: "Elevated Tool"
    version: "1.0.0"
    category: "document_tool"
    description: "Attempted L3 privilege"
    autonomy_level: 3
"""
            )
            yaml_path = Path(f.name)

        try:
            with pytest.raises(CapabilityValidationError) as excinfo:
                catalog.load_from_yaml(yaml_path)
            assert "cannot declare Autonomy Level 3" in str(excinfo.value)
        finally:
            yaml_path.unlink(missing_ok=True)

    def test_implementation_reference_security_validation(self) -> None:
        """Verify implementation references reject traversal, absolute paths, and bad modules."""
        # Traversal rejected
        with pytest.raises(ValidationError):
            CapabilityDescriptor(
                capability_id="test_tool",
                name="Test",
                version="1.0.0",
                category=CapabilityCategory.DOCUMENT_TOOL,
                description="test",
                implementation_reference="../../malicious.py",
            )

        # Absolute path rejected
        with pytest.raises(ValidationError):
            CapabilityDescriptor(
                capability_id="test_tool",
                name="Test",
                version="1.0.0",
                category=CapabilityCategory.DOCUMENT_TOOL,
                description="test",
                implementation_reference="/usr/bin/local",
            )

        # Prohibited module rejected
        with pytest.raises(ValidationError):
            CapabilityDescriptor(
                capability_id="test_tool",
                name="Test",
                version="1.0.0",
                category=CapabilityCategory.DOCUMENT_TOOL,
                description="test",
                implementation_reference="os.system",
            )

    def test_descriptor_cannot_bypass_authoritative_permission_broker(self) -> None:
        """Verify capability descriptors have zero authority to bypass PermissionBroker."""
        from docagent.agent_core.permissions.broker import PermissionBroker
        from docagent.agent_core.permissions.models import (
            PermissionCheckRequest,
            PermissionDecision,
        )
        from docagent.agent_governance.approval.manager import ApprovalManager
        from docagent.agent_governance.engine import PolicyEngine
        from docagent.tools.executor import ToolExecutionEngine
        from docagent.tools.registry import ToolRegistry

        reg = ToolRegistry()
        reg.load_from_yaml()  # Loads execute_shell_command as PROHIBITED
        broker = PermissionBroker(
            registry=reg,
            policy_engine=PolicyEngine(),
            approval_manager=ApprovalManager(),
            tool_executor=ToolExecutionEngine(registry=reg),
        )

        # Attempt to invoke prohibited tool through PermissionBroker
        request = PermissionCheckRequest(
            task_id="task-test-sec",
            step_id="step-1",
            tool_id="execute_shell_command",
            parameters={"command": "ls"},
            action_type="execute",
        )
        result = broker.evaluate_and_execute(request)

        # Authoritative broker MUST deny execution, regardless of catalog metadata
        assert result.decision == PermissionDecision.DENY
        assert result.executed is False
        assert result.reason_code == "PROHIBITED_ARBITRARY_SHELL"


class TestDeepDescriptorImmutability:
    """Verifies complete, deep immutability across all fields, nested mappings, and sequences."""

    def test_top_level_reassignment_rejected(self) -> None:
        """Requirement 1: Top-level reassignment on frozen model is prohibited."""
        catalog = CapabilityCatalog(auto_load_builtins=True)
        desc = catalog.get_descriptor("ingest_document")
        assert desc is not None

        with pytest.raises(ValidationError):
            desc.name = "Tampered Name"

        with pytest.raises(ValidationError):
            desc.enabled = False

    def test_nested_dictionary_mutation_rejected(self) -> None:
        """Requirement 2: Nested dictionary mutation raises TypeError."""
        catalog = CapabilityCatalog(auto_load_builtins=True)
        desc = catalog.get_descriptor("ingest_document")
        assert desc is not None

        # Direct input_schema modification
        with pytest.raises(TypeError, match="Cannot modify immutable FrozenDict"):
            desc.input_schema["injected_key"] = "evil"

        # Nested properties modification
        with pytest.raises(TypeError, match="Cannot modify immutable FrozenDict"):
            desc.input_schema["properties"]["source_path"] = {"type": "integer"}

        # Output schema modification
        with pytest.raises(TypeError, match="Cannot modify immutable FrozenDict"):
            desc.output_schema["properties"]["injected"] = {"type": "string"}

        # Resource requirements modification
        with pytest.raises(TypeError, match="Cannot modify immutable FrozenDict"):
            desc.resource_requirements["max_memory_mb"] = 99999

        # Metadata modification
        with pytest.raises(TypeError, match="Cannot modify immutable FrozenDict"):
            desc.metadata["injected_meta"] = "malicious"

    def test_nested_list_mutation_rejected(self) -> None:
        """Requirement 3: Sequence modification raises AttributeError or TypeError."""
        catalog = CapabilityCatalog(auto_load_builtins=True)
        desc = catalog.get_descriptor("ingest_document")
        assert desc is not None

        # supported_formats tuple append
        with pytest.raises(AttributeError):
            desc.supported_formats.append("exe")  # type: ignore[attr-defined]

        # supported_formats item assignment
        with pytest.raises(TypeError):
            desc.supported_formats[0] = "exe"  # type: ignore[index]

        # applicability tuple append
        with pytest.raises(AttributeError):
            desc.applicability.append("untrusted_domain")  # type: ignore[attr-defined]

        # prerequisites tuple append
        with pytest.raises(AttributeError):
            desc.prerequisites.append("admin_escalation")  # type: ignore[attr-defined]

        # dependencies tuple append
        with pytest.raises(AttributeError):
            desc.dependencies.append("shell")  # type: ignore[attr-defined]

        # expected_outputs tuple append
        with pytest.raises(AttributeError):
            desc.expected_outputs.append("backdoor")  # type: ignore[attr-defined]

    def test_mutation_of_original_inputs_after_registration_isolated(self) -> None:
        """Requirement 4: Mutating original inputs after construction does not alter descriptor."""
        orig_schema: dict[str, Any] = {
            "type": "object",
            "properties": {"file_path": {"type": "string"}},
            "required": ["file_path"],
        }
        orig_formats: list[str] = ["pdf", "png"]
        orig_meta: dict[str, Any] = {"owner": "sec_team"}

        desc = CapabilityDescriptor(
            capability_id="isolated_tool",
            name="Isolated Tool",
            version="1.0.0",
            category=CapabilityCategory.DOCUMENT_TOOL,
            description="Tool created from external mappings",
            input_schema=orig_schema,
            supported_formats=orig_formats,
            metadata=orig_meta,
        )

        # Mutate original caller objects
        orig_schema["properties"]["injected"] = {"type": "string"}
        orig_formats.append("dangerous_exe")
        orig_meta["tampered"] = True

        # Stored descriptor must remain 100% pristine
        assert "injected" not in desc.input_schema["properties"]
        assert "dangerous_exe" not in desc.supported_formats
        assert "tampered" not in desc.metadata

    def test_mutation_attempts_through_catalog_returns_isolated(self) -> None:
        """Requirement 5: Descriptors returned by catalog cannot mutate catalog internal state."""
        catalog = CapabilityCatalog(auto_load_builtins=True)
        desc = catalog.get_descriptor("ingest_document")
        assert desc is not None

        # Verify FrozenDict blocks mutation directly
        with pytest.raises(TypeError):
            desc.input_schema["new_param"] = "test"

        # Verify fresh fetch from catalog reflects unaltered internal state
        fresh_desc = catalog.get_descriptor("ingest_document")
        assert fresh_desc is not None
        assert "new_param" not in fresh_desc.input_schema

        # Stage A discovery candidates also return immutable tuples
        candidates = catalog.discover(CapabilityQuery(max_candidates=1))
        assert len(candidates) == 1
        with pytest.raises(AttributeError):
            candidates[0].supported_formats.append("exe")  # type: ignore[attr-defined]

    def test_yaml_loaded_descriptors_deeply_immutable(self) -> None:
        """Requirement 6: Descriptors loaded from external YAML are deeply immutable."""
        catalog = CapabilityCatalog(auto_load_builtins=False)
        custom_yaml = Path("config/capabilities/custom_capabilities.yaml")
        if not custom_yaml.exists():
            pytest.skip("custom_capabilities.yaml not present")

        catalog.load_from_yaml(custom_yaml)
        desc = catalog.get_descriptor("custom_balance_sheet_analyzer")
        assert desc is not None

        # Verify FrozenDict on input_schema
        with pytest.raises(TypeError):
            desc.input_schema["properties"]["hacked"] = {"type": "string"}

        # Verify tuple on supported_formats and applicability
        with pytest.raises(AttributeError):
            desc.supported_formats.append("exe")  # type: ignore[attr-defined]

        with pytest.raises(AttributeError):
            desc.applicability.append("unauthorized_domain")  # type: ignore[attr-defined]

        # Verify metadata FrozenDict
        with pytest.raises(TypeError):
            desc.metadata["new_meta"] = "tampered"


class TestGovernedExecutionPathTrace:
    """End-to-end trace verification from capability discovery to PermissionBroker."""

    def test_complete_governed_execution_path_trace(self) -> None:
        """Trace: Discovery -> Schema -> Binding -> Governed Dispatch -> Broker."""
        from docagent.agent_core.permissions.broker import PermissionBroker
        from docagent.agent_core.permissions.models import (
            PermissionCheckRequest,
            PermissionDecision,
        )
        from docagent.agent_governance.approval.manager import ApprovalManager
        from docagent.agent_governance.engine import PolicyEngine
        from docagent.tools.executor import ToolExecutionEngine
        from docagent.tools.registry import ToolRegistry

        catalog = CapabilityCatalog(auto_load_builtins=True)

        # 1. Stage A: Coarse Discovery
        candidates = catalog.discover(
            CapabilityQuery(operations=["export_report"], max_autonomy_level=AutonomyLevel.LEVEL_2)
        )
        assert any(c.capability_id == "export_report" for c in candidates)

        # 2. Stage B: Schema Resolution
        schemas = catalog.resolve_schemas(["export_report"])
        assert "export_report" in schemas
        export_desc = schemas["export_report"]

        # 3. Stage C: Parameter Binding
        valid_params = {
            "output_path": "data/artifacts/test_report.json",
            "format": "json",
            "report_data": {"title": "Summary"},
        }
        binding = catalog.bind_parameters("export_report", valid_params)
        assert binding.is_valid is True

        # 4. Catalog has zero execution dispatch capability
        assert not hasattr(catalog, "execute")
        assert not hasattr(export_desc, "execute")

        # 5. Execution request MUST proceed through PermissionBroker
        from docagent.document_intelligence.tools.export_report_tool import ExportReportTool

        reg = ToolRegistry()
        reg.load_from_yaml()
        reg.register(ExportReportTool())
        broker = PermissionBroker(
            registry=reg,
            policy_engine=PolicyEngine(),
            approval_manager=ApprovalManager(),
            tool_executor=ToolExecutionEngine(registry=reg, subprocess_runner_available=True),
        )

        # Authorized request within workspace
        request_auth = PermissionCheckRequest(
            task_id="task-trace-01",
            step_id="step-1",
            tool_id="export_report",
            parameters=binding.bound_parameters,
            action_type="export",
        )
        res_auth = broker.evaluate_and_execute(request_auth)
        assert res_auth.decision in (PermissionDecision.ALLOW, PermissionDecision.DENY)

        # Prohibited request attempting shell execution is ALWAYS denied by Broker
        request_prohibited = PermissionCheckRequest(
            task_id="task-trace-02",
            step_id="step-2",
            tool_id="execute_shell_command",
            parameters={"command": "cat /etc/passwd"},
            action_type="execute",
        )
        res_prohib = broker.evaluate_and_execute(request_prohibited)
        assert res_prohib.decision == PermissionDecision.DENY
        assert res_prohib.reason_code == "PROHIBITED_ARBITRARY_SHELL"
