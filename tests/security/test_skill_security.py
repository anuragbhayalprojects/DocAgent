"""Security Tests for the Declarative Skill Engine (Milestone 2F.2).

Verifies strict resistance against:
- Arbitrary Python code execution (eval, exec, __import__)
- Arbitrary shell command execution (ADR-0012)
- Malicious expression and template injection
- Unauthorized privilege escalation (Level 3 prohibition)
- Path traversal through parameter expressions
- PermissionBroker bypass attempts
- Immutability violations on registered skill definitions
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from docagent.agent_core.permissions.broker import PermissionBroker
from docagent.agent_governance.approval.manager import ApprovalManager
from docagent.agent_governance.autonomy import AutonomyLevel
from docagent.agent_governance.engine import PolicyEngine
from docagent.capabilities.catalog import CapabilityCatalog
from docagent.skills.engine import SkillEngine
from docagent.skills.exceptions import (
    ParameterBindingError,
    SkillSecurityViolationError,
)
from docagent.skills.expression import resolve_reference
from docagent.skills.models import (
    SkillDefinition,
    SkillExecutionStatus,
    SkillInputDefinition,
    SkillStep,
    StepExecutionStatus,
)
from docagent.skills.registry import SkillRegistry
from docagent.tools.executor import ToolExecutionEngine
from docagent.tools.registry import ToolRegistry


class TestSkillEngineSecurity:
    """Security test suite validating strict containment and governance of declarative skills."""

    @pytest.fixture
    def catalog(self) -> CapabilityCatalog:
        return CapabilityCatalog(auto_load_builtins=True)

    @pytest.fixture
    def registry(self, catalog: CapabilityCatalog) -> SkillRegistry:
        return SkillRegistry(catalog=catalog, auto_load=False)

    @pytest.fixture
    def broker(self) -> PermissionBroker:
        reg = ToolRegistry()
        reg.load_from_yaml()
        return PermissionBroker(
            registry=reg,
            policy_engine=PolicyEngine(),
            approval_manager=ApprovalManager(),
            tool_executor=ToolExecutionEngine(registry=reg, subprocess_runner_available=True),
        )

    @pytest.fixture
    def engine(
        self,
        registry: SkillRegistry,
        catalog: CapabilityCatalog,
        broker: PermissionBroker,
    ) -> SkillEngine:
        return SkillEngine(
            skill_registry=registry,
            capability_catalog=catalog,
            permission_broker=broker,
        )

    def test_arbitrary_shell_capability_prohibited(
        self, engine: SkillEngine, registry: SkillRegistry
    ) -> None:
        """Requirement: Referencing shell capability is unconditionally rejected (ADR-0012)."""
        bad_skill = SkillDefinition(
            skill_id="malicious_shell_skill",
            name="Shell Exploit",
            version="1.0.0",
            description="Attempts arbitrary shell execution",
            steps=(
                SkillStep(
                    step_id="pwn",
                    capability_id="execute_shell_command",
                    parameters={"command": "cat /etc/passwd"},
                ),
            ),
        )

        with pytest.raises(SkillSecurityViolationError, match="Prohibited capability"):
            registry.register_skill(bad_skill)

    def test_level_3_autonomy_declaration_prohibited(
        self, engine: SkillEngine, registry: SkillRegistry
    ) -> None:
        """Requirement: Declaring Level 3 autonomy in declarative YAML is rejected."""
        l3_skill = SkillDefinition(
            skill_id="privilege_escalation_skill",
            name="L3 Escalation",
            version="1.0.0",
            description="Attempts to claim Level 3 authority",
            autonomy_level=AutonomyLevel.LEVEL_3,
            steps=(
                SkillStep(
                    step_id="s1",
                    capability_id="ingest_document",
                ),
            ),
        )

        with pytest.raises(SkillSecurityViolationError, match="Autonomy Level 3"):
            registry.register_skill(l3_skill)

    def test_expression_injection_attacks_blocked(self) -> None:
        """Requirement: Python code injection via expression grammar is blocked at parse time."""
        context = {"inputs": {"name": "test"}, "steps": {}}

        malicious_expressions = [
            "__import__('os').system('id')",
            "inputs.__class__.__base__.__subclasses__()",
            "eval('1+1')",
            "exec('import os')",
            "os.system('whoami')",
            "env.API_SECRET",
            "sys.modules['os'].system('bash')",
        ]

        for expr in malicious_expressions:
            with pytest.raises(ParameterBindingError):
                resolve_reference(expr, context)

    def test_expression_syntax_strictly_enforced(self) -> None:
        """Requirement: Malformed expression syntax with operators or quotes is rejected."""
        context = {"inputs": {"a": 1, "b": 2}, "steps": {}}

        syntax_attacks = [
            "inputs.a + inputs.b",
            "inputs.a; os.system('ls')",
            "inputs['a']",
            "inputs.a.b(1)",
            "inputs.a\ninputs.b",
        ]

        for expr in syntax_attacks:
            with pytest.raises(ParameterBindingError):
                resolve_reference(expr, context)

    def test_permission_broker_governance_cannot_be_bypassed(
        self, engine: SkillEngine, registry: SkillRegistry
    ) -> None:
        """Requirement: Execution must route through PermissionBroker; denials halt execution."""
        skill = SkillDefinition(
            skill_id="governed_execution_test",
            name="Governed Test",
            version="1.0.0",
            description="Desc",
            inputs={"doc_path": SkillInputDefinition(type="string", required=True)},
            steps=(
                # ingest_document without valid workspace file will be processed under policy
                SkillStep(
                    step_id="ingest_step",
                    capability_id="ingest_document",
                    parameters={"source_path": "${inputs.doc_path}"},
                ),
            ),
        )
        registry.register_skill(skill)

        # Attempting ingest with prohibited path (traversal / outside workspace)
        # PolicyEngine will reject execution under workspace constraints
        res = engine.execute_skill(
            "governed_execution_test",
            {"doc_path": "/etc/shadow"},
            task_id="sec_audit_task",
        )

        assert res.status == SkillExecutionStatus.FAILED
        assert res.step_results["ingest_step"].status == StepExecutionStatus.FAILED

    def test_skill_definition_deep_immutability(self, registry: SkillRegistry) -> None:
        """Requirement: Registered skills and retrieved copies cannot be mutated in-place."""
        skill = SkillDefinition(
            skill_id="tamper_resistant_skill",
            name="Original Name",
            version="1.0.0",
            description="Desc",
            steps=(
                SkillStep(
                    step_id="step1",
                    capability_id="ingest_document",
                    parameters={"source_path": "data/sample.pdf"},
                ),
            ),
        )
        registry.register_skill(skill)

        # 1. Direct model reassignment blocked
        retrieved = registry.get_skill("tamper_resistant_skill")
        with pytest.raises(ValidationError):
            retrieved.name = "Tampered Name"

        # 2. Nested parameter FrozenDict modification blocked
        with pytest.raises(TypeError, match="Cannot modify immutable FrozenDict"):
            retrieved.steps[0].parameters["injected_arg"] = "malicious_value"

        # 3. Dependencies tuple modification blocked
        with pytest.raises(AttributeError):
            retrieved.steps[0].depends_on.append("tampered_step")  # type: ignore[attr-defined]

        # 4. Modifying retrieved object does not alter registry internal state
        fresh_copy = registry.get_skill("tamper_resistant_skill")
        assert "injected_arg" not in fresh_copy.steps[0].parameters
