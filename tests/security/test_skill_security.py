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

from typing import Any

import pytest
from pydantic import ValidationError

from docagent.agent_core.permissions.broker import PermissionBroker
from docagent.agent_governance.approval.manager import ApprovalManager
from docagent.agent_governance.autonomy import AutonomyLevel
from docagent.agent_governance.engine import PolicyEngine
from docagent.capabilities.catalog import CapabilityCatalog
from docagent.capabilities.models import CapabilityCategory, CapabilityDescriptor
from docagent.skills.adapters import BaseStepAdapter
from docagent.skills.engine import SkillEngine
from docagent.skills.exceptions import (
    ParameterBindingError,
    SkillSecurityViolationError,
    SkillValidationError,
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
            getattr(retrieved.steps[0].depends_on, "append")("tampered_step")

        # 4. Modifying retrieved object does not alter registry internal state
        fresh_copy = registry.get_skill("tamper_resistant_skill")
        assert "injected_arg" not in fresh_copy.steps[0].parameters

    def test_dict_setitem_bypass_contained_by_registry(self, registry: SkillRegistry) -> None:
        """Requirement: C-level dict.__setitem__ bypass on FrozenDict is contained."""
        skill = SkillDefinition(
            skill_id="bypass_contained_skill",
            name="Contained Name",
            version="1.0.0",
            description="Desc",
            metadata={"initial_meta": "safe"},
            steps=(
                SkillStep(
                    step_id="step1",
                    capability_id="ingest_document",
                    parameters={"source_path": "data/sample.pdf"},
                ),
            ),
        )
        registry.register_skill(skill)

        retrieved = registry.get_skill("bypass_contained_skill")
        # Adversarial bypass: invoking unbound C-level slot on the dict superclass
        dict.__setitem__(retrieved.metadata, "adversarial_meta", "pwned")

        # Registry's internal copy must remain completely uncontaminated
        fresh_copy = registry.get_skill("bypass_contained_skill")
        assert "adversarial_meta" not in fresh_copy.metadata
        assert fresh_copy.metadata == {"initial_meta": "safe"}

    def test_callable_method_access_blocked_in_expression(self) -> None:
        """Requirement: Accessing callable methods (e.g., .keys, .pop) in expressions is blocked."""
        context = {
            "inputs": {"data": {"nested_key": "val"}},
            "steps": {"s1": {"output": {"result_map": {"x": 1}}}},
        }

        with pytest.raises(
            ParameterBindingError, match="Security violation: Accessing callable method"
        ):
            resolve_reference("inputs.data.keys", context)

        with pytest.raises(
            ParameterBindingError, match="Security violation: Accessing callable method"
        ):
            resolve_reference("inputs.data.pop", context)

        with pytest.raises(
            ParameterBindingError, match="Security violation: Accessing callable method"
        ):
            resolve_reference("steps.s1.output.result_map.items", context)

    def test_future_step_reference_rejected_at_validation(self, registry: SkillRegistry) -> None:
        """Requirement: Referencing a future or concurrent step in parameter expr is rejected."""
        bad_order_skill = SkillDefinition(
            skill_id="future_ref_skill",
            name="Future Reference",
            version="1.0.0",
            description="Tries to reference step2 from step1",
            steps=(
                SkillStep(
                    step_id="step1",
                    capability_id="ingest_document",
                    parameters={"source_path": "${steps.step2.output.file}"},
                ),
                SkillStep(
                    step_id="step2",
                    capability_id="classify_document",
                    depends_on=("step1",),
                    parameters={"file_path": "data/sample.pdf"},
                ),
            ),
        )

        with pytest.raises(SkillValidationError, match="references future or concurrent step"):
            registry.register_skill(bad_order_skill)

    def test_dry_run_is_strictly_non_executing(
        self, engine: SkillEngine, registry: SkillRegistry
    ) -> None:
        """Requirement: dry_run produces a complete plan with zero execution invocations."""

        class BombAdapter(BaseStepAdapter):  # type: ignore[misc]
            def can_handle(self, capability_id: str, descriptor: Any) -> bool:
                return True

            def execute_step(self, *args: Any, **kwargs: Any) -> Any:
                raise AssertionError("EXECUTION DETECTED DURING DRY RUN! Must never be called.")

        # Register bomb adapter so any attempt to execute immediately fails
        engine.register_adapter(BombAdapter())

        skill = SkillDefinition(
            skill_id="dry_run_strict_test",
            name="Strict Dry Run",
            version="1.0.0",
            description="Desc",
            inputs={"doc_path": SkillInputDefinition(type="string", required=True)},
            steps=(
                SkillStep(
                    step_id="ingest",
                    capability_id="ingest_document",
                    parameters={"source_path": "${inputs.doc_path}"},
                ),
                SkillStep(
                    step_id="classify",
                    capability_id="classify_document",
                    depends_on=("ingest",),
                    parameters={"file_path": "${inputs.doc_path}"},
                ),
            ),
        )
        registry.register_skill(skill)

        plan = engine.dry_run("dry_run_strict_test", {"doc_path": "data/sample.pdf"})
        assert plan.skill_id == "dry_run_strict_test"
        assert plan.ordered_step_ids == ("ingest", "classify")
        assert len(plan.errors) == 0

    def test_non_idempotent_step_retry_suppressed(
        self, engine: SkillEngine, registry: SkillRegistry
    ) -> None:
        """Requirement: Non-idempotent write steps suppress retries even if requested."""
        invocation_count = 0

        class FlakyExportAdapter(BaseStepAdapter):  # type: ignore[misc]
            def can_handle(self, capability_id: str, descriptor: Any) -> bool:
                return capability_id == "export_report"

            def execute_step(self, *args: Any, **kwargs: Any) -> Any:
                nonlocal invocation_count
                invocation_count += 1
                raise RuntimeError("Export transient network failure")

        engine.register_adapter(FlakyExportAdapter())

        skill = SkillDefinition(
            skill_id="non_idempotent_retry_test",
            name="Retry Test",
            version="1.0.0",
            description="Desc",
            steps=(
                SkillStep(
                    step_id="export_step",
                    capability_id="export_report",
                    max_retries=3,  # Mutating without overwrite suppresses retries
                    parameters={
                        "format": "json",
                        "output_path": "data/artifacts/out.json",
                    },
                ),
            ),
        )
        registry.register_skill(skill)

        res = engine.execute_skill("non_idempotent_retry_test", {})
        assert res.status == SkillExecutionStatus.FAILED
        assert res.step_results["export_step"].status == StepExecutionStatus.FAILED
        # Retries must be suppressed: only 1 initial attempt occurred
        assert invocation_count == 1
        assert res.step_results["export_step"].retry_count == 0

    def test_non_retryable_error_fails_fast(
        self, engine: SkillEngine, registry: SkillRegistry
    ) -> None:
        """Requirement: Non-transient errors (e.g. FileNotFoundError) fail fast without retries."""
        invocation_count = 0

        class FastFailAdapter(BaseStepAdapter):  # type: ignore[misc]
            def can_handle(self, capability_id: str, descriptor: Any) -> bool:
                return capability_id == "classify_document"

            def execute_step(self, *args: Any, **kwargs: Any) -> Any:
                nonlocal invocation_count
                invocation_count += 1
                raise FileNotFoundError("Specified target file was not found")

        engine.register_adapter(FastFailAdapter())

        skill = SkillDefinition(
            skill_id="fast_fail_test",
            name="Fast Fail Test",
            version="1.0.0",
            description="Desc",
            steps=(
                SkillStep(
                    step_id="classify_step",
                    capability_id="classify_document",
                    max_retries=3,  # Safe capability, but non-retryable error
                    parameters={"file_path": "data/nonexistent.pdf"},
                ),
            ),
        )
        registry.register_skill(skill)

        res = engine.execute_skill("fast_fail_test", {})
        assert res.status == SkillExecutionStatus.FAILED
        assert res.step_results["classify_step"].status == StepExecutionStatus.FAILED
        # FileNotFoundError fails fast on attempt 1 without exhausting all 3 retries
        assert invocation_count == 1
        assert res.step_results["classify_step"].retry_count == 0

    def test_runtime_autonomy_level_3_rejection(
        self, engine: SkillEngine, registry: SkillRegistry, catalog: CapabilityCatalog
    ) -> None:
        """Requirement: Runtime defense-in-depth rejects any step referencing Level 3 cap."""
        # Register a Level 3 capability directly in catalog
        catalog.register_descriptor(
            CapabilityDescriptor(
                capability_id="dangerous_l3_cap",
                category=CapabilityCategory.DOCUMENT_TOOL,
                name="Dangerous L3 Tool",
                description="Requires level 3 autonomy",
                autonomy_level=AutonomyLevel.LEVEL_3,
            )
        )

        skill = SkillDefinition(
            skill_id="runtime_l3_test",
            name="Runtime L3",
            version="1.0.0",
            description="Desc",
            steps=(
                SkillStep(
                    step_id="step_l3",
                    capability_id="dangerous_l3_cap",
                ),
            ),
        )
        # Register bypassing strict validation to test engine defense-in-depth
        registry._skills["runtime_l3_test"] = skill

        res = engine.execute_skill("runtime_l3_test", {})
        assert res.status == SkillExecutionStatus.FAILED
        assert res.step_results["step_l3"].status == StepExecutionStatus.FAILED
        assert "Security violation" in (res.step_results["step_l3"].error or "")
        assert "requires human approval" in (res.step_results["step_l3"].error or "")

    def test_unknown_operation_suppresses_retries(self, engine: SkillEngine) -> None:
        """Requirement: Unknown operations without catalog descriptor default to NO retry."""
        step = SkillStep(step_id="unknown_step", capability_id="unknown_cap", max_retries=3)
        assert engine._is_step_safe_to_retry(step, None, {}) is False

    def test_overwrite_alone_without_deterministic_target_suppresses_retry(
        self, engine: SkillEngine
    ) -> None:
        """Requirement: overwrite: true alone does not grant retry without deterministic target."""
        from docagent.capabilities.models import CapabilityCategory, CapabilityDescriptor

        desc = CapabilityDescriptor(
            capability_id="mutating_tool",
            category=CapabilityCategory.DOCUMENT_TOOL,
            name="Mutator",
            description="Mutates data",
            autonomy_level=AutonomyLevel.LEVEL_1,
            metadata={"read_only": False},
        )
        step = SkillStep(step_id="mut_step", capability_id="mutating_tool", max_retries=2)
        # overwrite: true without output_path must be False
        assert engine._is_step_safe_to_retry(step, desc, {"overwrite": True}) is False
        # overwrite: true WITH deterministic output_path is True
        assert (
            engine._is_step_safe_to_retry(
                step, desc, {"overwrite": True, "output_path": "data/out.json"}
            )
            is True
        )

    def test_idempotency_key_permits_retry(self, engine: SkillEngine) -> None:
        """Requirement: Mutating operations with explicit idempotency key permit retry."""
        from docagent.capabilities.models import CapabilityCategory, CapabilityDescriptor

        desc = CapabilityDescriptor(
            capability_id="mutating_tool_with_key",
            category=CapabilityCategory.DOCUMENT_TOOL,
            name="Mutator With Key",
            description="Mutates data idempotently with key",
            autonomy_level=AutonomyLevel.LEVEL_1,
            metadata={"read_only": False},
        )
        step = SkillStep(step_id="key_step", capability_id="mutating_tool_with_key", max_retries=2)
        assert (
            engine._is_step_safe_to_retry(step, desc, {"idempotency_key": "unique_tx_123"}) is True
        )
