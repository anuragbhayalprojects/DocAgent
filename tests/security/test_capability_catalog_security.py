"""Security Tests for the Capability Catalog (Milestone 2F.1).

Verifies resistance against injection, permission escalation, path traversal,
malformed configurations, and arbitrary executable code embedding.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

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
