"""Declarative Skill Execution Engine (Milestone 2F.2).

Coordinates skill pre-flight dry-runs and governed multi-step workflow execution
across document tools, pipelines, task recipes, and model inference without dynamic code.
"""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from docagent.agent_core.permissions.broker import PermissionBroker
from docagent.agent_governance.autonomy import AutonomyLevel
from docagent.capabilities.catalog import CapabilityCatalog
from docagent.capabilities.models import CapabilityDescriptor
from docagent.document_intelligence.pipeline.pipeline_factory import PipelineFactory
from docagent.document_intelligence.recipes.registry import RecipeRegistry
from docagent.models.gateway.gateway import ModelGateway
from docagent.observability.events import EventRecorder, EventTypes
from docagent.skills.adapters import (
    BaseStepAdapter,
    ModelStepAdapter,
    PipelineStepAdapter,
    RecipeStepAdapter,
    ToolStepAdapter,
)
from docagent.skills.exceptions import (
    ParameterBindingError,
    SkillExecutionError,
    SkillSecurityViolationError,
    SkillValidationError,
)
from docagent.skills.expression import (
    resolve_reference,
    resolve_step_parameters,
)
from docagent.skills.models import (
    SkillDefinition,
    SkillExecutionPlan,
    SkillExecutionResult,
    SkillExecutionStatus,
    SkillInputDefinition,
    SkillStep,
    StepExecutionResult,
    StepExecutionStatus,
)
from docagent.skills.registry import SkillRegistry
from docagent.skills.validator import SkillValidator

logger = logging.getLogger("docagent.skills.engine")


class SkillEngine:
    """Orchestrator for validating, dry-running, and executing declarative skills."""

    def __init__(
        self,
        skill_registry: SkillRegistry,
        capability_catalog: CapabilityCatalog,
        permission_broker: PermissionBroker | None = None,
        pipeline_factory: PipelineFactory | None = None,
        recipe_registry: RecipeRegistry | None = None,
        model_gateway: ModelGateway | None = None,
        event_recorder: EventRecorder | None = None,
    ) -> None:
        self.registry = skill_registry
        self.catalog = capability_catalog
        self.broker = permission_broker
        self.factory = pipeline_factory
        self.recipe_registry = recipe_registry
        self.model_gateway = model_gateway
        self.recorder = event_recorder

        self.validator = SkillValidator(catalog=self.catalog)

        # Register typed capability execution adapters
        self.adapters: list[BaseStepAdapter] = []
        if self.broker:
            self.adapters.append(ToolStepAdapter(broker=self.broker))
        if self.factory:
            pipeline_adapter = PipelineStepAdapter(pipeline_factory=self.factory)
            self.adapters.append(pipeline_adapter)
            if self.recipe_registry:
                self.adapters.append(
                    RecipeStepAdapter(
                        recipe_registry=self.recipe_registry,
                        pipeline_adapter=pipeline_adapter,
                    )
                )
        if self.model_gateway:
            self.adapters.append(ModelStepAdapter(model_gateway=self.model_gateway))

    def register_adapter(self, adapter: BaseStepAdapter) -> None:
        """Register a custom or test capability execution adapter."""
        self.adapters.insert(0, adapter)

    # -------------------------------------------------------------------------
    # Input Validation & Sanitization
    # -------------------------------------------------------------------------

    def validate_inputs(
        self,
        skill: SkillDefinition,
        raw_inputs: dict[str, Any],
    ) -> dict[str, Any]:
        """Validate caller-provided inputs against skill input specifications and apply defaults."""
        validated: dict[str, Any] = {}

        for input_name, input_spec in skill.inputs.items():
            if input_name in raw_inputs:
                val = raw_inputs[input_name]
                self._validate_input_type(input_name, val, input_spec)
                validated[input_name] = val
            elif input_spec.required:
                if input_spec.default is not None:
                    validated[input_name] = input_spec.default
                else:
                    raise SkillValidationError(
                        f"Missing required skill input '{input_name}' for skill '{skill.skill_id}'"
                    )
            else:
                validated[input_name] = input_spec.default

        return validated

    @staticmethod
    def _validate_input_type(name: str, val: Any, spec: SkillInputDefinition) -> None:
        type_checks: dict[str, Callable[[Any], bool]] = {
            "string": lambda v: isinstance(v, str),
            "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
            "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
            "boolean": lambda v: isinstance(v, bool),
            "array": lambda v: isinstance(v, (list, tuple)),
            "object": lambda v: isinstance(v, dict),
        }

        def default_checker(v: Any) -> bool:
            return True

        checker = type_checks.get(spec.type.lower(), default_checker)
        if not checker(val):
            raise SkillValidationError(
                f"Input '{name}' has invalid type '{type(val).__name__}'; expected '{spec.type}'"
            )

        if spec.enum and val not in spec.enum:
            raise SkillValidationError(
                f"Input '{name}' value {val!r} is not in permitted enum choices: {list(spec.enum)}"
            )

    # -------------------------------------------------------------------------
    # Dry-Run Mode (Non-Executing Pre-flight Verification)
    # -------------------------------------------------------------------------

    def dry_run(
        self,
        skill_id: str,
        inputs: dict[str, Any],
    ) -> SkillExecutionPlan:
        """Construct a complete, genuine non-executing execution plan for the skill.

        Verifies inputs, dependency ordering, required capabilities, permissions,
        and parameter bindings without executing any tools or mutating state.
        """
        skill = self.registry.get_skill(skill_id)
        if not skill.enabled:
            raise SkillValidationError(f"Cannot dry-run disabled skill '{skill_id}'")

        validated_inputs = self.validate_inputs(skill, inputs)
        ordered_steps = self.validator.topological_sort(skill.steps)

        warnings: list[str] = []
        errors: list[str] = []
        bound_params: dict[str, dict[str, Any]] = {}
        dep_graph: dict[str, list[str]] = {s.step_id: list(s.depends_on) for s in skill.steps}

        required_caps: list[str] = []
        required_perms: set[str] = set()
        max_autonomy = skill.autonomy_level
        potential_approval = False
        total_timeout = 0.0

        # Simulated context for static expressions
        mock_context: dict[str, Any] = {"inputs": validated_inputs, "steps": {}}

        for step in ordered_steps:
            required_caps.append(step.capability_id)
            desc: CapabilityDescriptor | None = self.catalog.get_descriptor(step.capability_id)

            if desc is None:
                errors.append(
                    f"Step '{step.step_id}' references unknown capability '{step.capability_id}'"
                )
            else:
                for perm in desc.required_permissions:
                    required_perms.add(perm)

                # Authoritative effective autonomy is maximum across all composed capabilities
                if desc.autonomy_level.value > max_autonomy.value:
                    max_autonomy = desc.autonomy_level

                if desc.autonomy_level == AutonomyLevel.LEVEL_3:
                    potential_approval = True
                    errors.append(
                        f"Step '{step.step_id}' references Level 3 capability "
                        f"'{step.capability_id}' (prohibited)"
                    )

            # Accumulate step timeout
            step_timeout = step.timeout_seconds or 30.0
            total_timeout += step_timeout

            # Attempt static parameter resolution (for parameters dependent solely on inputs)
            try:
                # We attempt resolving; if it references future step outputs, record placeholders
                resolved_p: dict[str, Any] = {}
                for pk, pv in step.parameters.items():
                    try:
                        resolved_p[pk] = resolve_step_parameters({pk: pv}, mock_context)[pk]
                    except ParameterBindingError:
                        resolved_p[pk] = f"<pending_runtime_output: {pv}>"
                bound_params[step.step_id] = resolved_p
            except Exception as e:
                warnings.append(f"Step '{step.step_id}' parameter binding pre-check warning: {e}")

            # Register mock output for downstream steps in dry-run
            mock_context["steps"][step.step_id] = {
                "output": {
                    "document_id": "mock_doc_id",
                    "canonical_path": "data/artifacts/mock_cdo.json",
                    "tables": [],
                    "summary": {},
                    "output_path": "data/artifacts/mock_out.json",
                }
            }

        return SkillExecutionPlan(
            skill_id=skill.skill_id,
            version=skill.version,
            ordered_step_ids=tuple(s.step_id for s in ordered_steps),
            ordered_steps=tuple(ordered_steps),
            dependency_graph=dep_graph,
            resolved_inputs=validated_inputs,
            bound_parameters=bound_params,
            required_capabilities=tuple(required_caps),
            required_permissions=tuple(sorted(required_perms)),
            autonomy_level=max_autonomy,
            potential_approval_required=potential_approval,
            estimated_timeout_seconds=total_timeout,
            warnings=tuple(warnings),
            errors=tuple(errors),
        )

    # -------------------------------------------------------------------------
    # Governed Skill Execution
    # -------------------------------------------------------------------------

    def execute_skill(
        self,
        skill_id: str,
        inputs: dict[str, Any],
        task_id: str = "DEFAULT_TASK",
        execution_id: str | None = None,
    ) -> SkillExecutionResult:
        """Execute a declarative multi-step skill with governance and dependency propagation."""
        exec_id = execution_id or str(uuid.uuid4())
        start_time = datetime.now(UTC)
        start_mono = time.monotonic()

        skill = self.registry.get_skill(skill_id)
        if not skill.enabled:
            raise SkillExecutionError(
                f"Skill '{skill_id}' is disabled and cannot be executed.",
                skill_id=skill_id,
            )

        validated_inputs = self.validate_inputs(skill, inputs)
        ordered_steps = self.validator.topological_sort(skill.steps)

        if self.recorder and task_id:
            self.recorder.record(
                task_id=task_id,
                event_type=EventTypes.SKILL_STARTED,
                payload={
                    "skill_id": skill.skill_id,
                    "version": skill.version,
                    "execution_id": exec_id,
                    "step_count": len(ordered_steps),
                },
            )

        step_results: dict[str, StepExecutionResult] = {}
        runtime_context: dict[str, Any] = {"inputs": validated_inputs, "steps": {}}
        failed_mandatory_step: str | None = None
        skill_errors: list[str] = []

        for step in ordered_steps:
            step_start = datetime.now(UTC)
            step_mono = time.monotonic()

            # 1. Check if previous mandatory step failed
            if failed_mandatory_step:
                step_results[step.step_id] = StepExecutionResult(
                    step_id=step.step_id,
                    capability_id=step.capability_id,
                    status=StepExecutionStatus.SKIPPED,
                    start_time=step_start,
                    end_time=datetime.now(UTC),
                    duration_ms=0.0,
                    error=f"Preceding mandatory step '{failed_mandatory_step}' failed",
                )
                if self.recorder and task_id:
                    self.recorder.record(
                        task_id=task_id,
                        event_type=EventTypes.SKILL_STEP_SKIPPED,
                        payload={"skill_id": skill.skill_id, "step_id": step.step_id},
                    )
                continue

            # 2. Check explicit step dependencies
            dep_failed = False
            for dep_id in step.depends_on:
                dep_res = step_results.get(dep_id)
                if dep_res is None or dep_res.status != StepExecutionStatus.COMPLETED:
                    dep_failed = True
                    break

            if dep_failed:
                step_results[step.step_id] = StepExecutionResult(
                    step_id=step.step_id,
                    capability_id=step.capability_id,
                    status=StepExecutionStatus.SKIPPED,
                    start_time=step_start,
                    end_time=datetime.now(UTC),
                    duration_ms=0.0,
                    error=f"Dependency in {list(step.depends_on)} did not complete",
                )
                if not step.optional:
                    failed_mandatory_step = step.step_id
                continue

            # 3. Resolve parameter expressions
            if self.recorder and task_id:
                self.recorder.record(
                    task_id=task_id,
                    event_type=EventTypes.SKILL_STEP_STARTED,
                    payload={
                        "skill_id": skill.skill_id,
                        "step_id": step.step_id,
                        "capability_id": step.capability_id,
                    },
                )

            try:
                resolved_params = resolve_step_parameters(step.parameters, runtime_context)
            except ParameterBindingError as pbe:
                err_msg = f"Parameter binding failed for step '{step.step_id}': {pbe}"
                logger.error(err_msg)
                skill_errors.append(err_msg)
                step_results[step.step_id] = StepExecutionResult(
                    step_id=step.step_id,
                    capability_id=step.capability_id,
                    status=StepExecutionStatus.FAILED,
                    start_time=step_start,
                    end_time=datetime.now(UTC),
                    duration_ms=(time.monotonic() - step_mono) * 1000,
                    error=err_msg,
                )
                if not step.optional:
                    failed_mandatory_step = step.step_id
                continue

            # 4. Check capability autonomy constraints & find matching adapter
            desc = self.catalog.get_descriptor(step.capability_id)
            if desc and desc.autonomy_level == AutonomyLevel.LEVEL_3:
                sec_err = (
                    f"Security violation: Step '{step.step_id}' references Level 3 capability "
                    f"'{step.capability_id}', which requires human approval and cannot be "
                    "executed autonomously."
                )
                logger.error(sec_err)
                skill_errors.append(sec_err)
                step_results[step.step_id] = StepExecutionResult(
                    step_id=step.step_id,
                    capability_id=step.capability_id,
                    status=StepExecutionStatus.FAILED,
                    start_time=step_start,
                    end_time=datetime.now(UTC),
                    duration_ms=(time.monotonic() - step_mono) * 1000,
                    error=sec_err,
                )
                if not step.optional:
                    failed_mandatory_step = step.step_id
                continue

            adapter = self._find_adapter(step.capability_id, desc)
            if not adapter:
                err_msg = f"No execution adapter available for capability '{step.capability_id}'"
                skill_errors.append(err_msg)
                step_results[step.step_id] = StepExecutionResult(
                    step_id=step.step_id,
                    capability_id=step.capability_id,
                    status=StepExecutionStatus.FAILED,
                    start_time=step_start,
                    end_time=datetime.now(UTC),
                    duration_ms=(time.monotonic() - step_mono) * 1000,
                    error=err_msg,
                )
                if not step.optional:
                    failed_mandatory_step = step.step_id
                continue

            # 5. Execute with bounded retries (enforcing idempotency & transient checks)
            step_output: dict[str, Any] | None = None
            step_error: str | None = None
            retry_count = 0

            can_retry = step.max_retries > 0 and self._is_step_safe_to_retry(
                step, desc, resolved_params
            )
            effective_retries = step.max_retries if can_retry else 0
            if step.max_retries > 0 and not can_retry:
                logger.info(
                    "Step '%s' declares max_retries=%d but capability '%s' is non-idempotent; "
                    "retries suppressed for safety.",
                    step.step_id,
                    step.max_retries,
                    step.capability_id,
                )

            for attempt in range(effective_retries + 1):
                try:
                    step_output = adapter.execute_step(
                        step=step,
                        resolved_parameters=resolved_params,
                        task_id=task_id,
                        execution_id=exec_id,
                        deadline=time.time() + (step.timeout_seconds or 60.0),
                    )
                    step_error = None
                    retry_count = attempt
                    break
                except SkillSecurityViolationError as sve:
                    # Security violations are terminal; do not retry
                    step_error = f"Security violation: {sve}"
                    logger.error("Terminal security violation in step '%s': %s", step.step_id, sve)
                    break
                except Exception as exc:
                    step_error = str(exc)
                    retry_count = attempt
                    logger.warning(
                        "Step '%s' attempt %d/%d failed: %s",
                        step.step_id,
                        attempt + 1,
                        effective_retries + 1,
                        exc,
                    )
                    if not self._is_retryable_error(exc):
                        logger.warning(
                            "Step '%s' error (%s) is non-retryable; skipping remaining retries.",
                            step.step_id,
                            type(exc).__name__,
                        )
                        break
                    if attempt < effective_retries:
                        time.sleep(0.1 * (2**attempt))

            step_duration_ms = (time.monotonic() - step_mono) * 1000
            step_end = datetime.now(UTC)

            if step_error is not None:
                skill_errors.append(f"Step '{step.step_id}' failed: {step_error}")
                step_results[step.step_id] = StepExecutionResult(
                    step_id=step.step_id,
                    capability_id=step.capability_id,
                    status=StepExecutionStatus.FAILED,
                    start_time=step_start,
                    end_time=step_end,
                    duration_ms=step_duration_ms,
                    error=step_error,
                    retry_count=retry_count,
                    executed=False,
                )
                if self.recorder and task_id:
                    self.recorder.record(
                        task_id=task_id,
                        event_type=EventTypes.SKILL_STEP_FAILED,
                        payload={
                            "skill_id": skill.skill_id,
                            "step_id": step.step_id,
                            "error": step_error,
                        },
                    )
                if not step.optional:
                    failed_mandatory_step = step.step_id
            else:
                step_results[step.step_id] = StepExecutionResult(
                    step_id=step.step_id,
                    capability_id=step.capability_id,
                    status=StepExecutionStatus.COMPLETED,
                    start_time=step_start,
                    end_time=step_end,
                    duration_ms=step_duration_ms,
                    output=step_output,
                    retry_count=retry_count,
                    executed=True,
                )
                runtime_context["steps"][step.step_id] = {"output": step_output}
                if self.recorder and task_id:
                    self.recorder.record(
                        task_id=task_id,
                        event_type=EventTypes.SKILL_STEP_COMPLETED,
                        payload={
                            "skill_id": skill.skill_id,
                            "step_id": step.step_id,
                            "duration_ms": step_duration_ms,
                        },
                    )

        # 6. Extract skill exported deliverables from output definitions
        exported_outputs: dict[str, Any] = {}
        for out_name, out_def in skill.outputs.items():
            try:
                exported_outputs[out_name] = resolve_reference(
                    out_def.source.lstrip("${").rstrip("}"),
                    runtime_context,
                )
            except Exception as e:
                logger.warning("Could not resolve skill output '%s': %s", out_name, e)
                exported_outputs[out_name] = None

        total_duration_ms = (time.monotonic() - start_mono) * 1000
        total_end = datetime.now(UTC)

        # 7. Determine overall execution status
        if failed_mandatory_step:
            final_status = SkillExecutionStatus.FAILED
        elif any(r.status == StepExecutionStatus.FAILED for r in step_results.values()):
            final_status = SkillExecutionStatus.PARTIALLY_COMPLETED
        else:
            final_status = SkillExecutionStatus.COMPLETED

        if self.recorder and task_id:
            event_type = (
                EventTypes.SKILL_COMPLETED
                if final_status != SkillExecutionStatus.FAILED
                else EventTypes.SKILL_FAILED
            )
            self.recorder.record(
                task_id=task_id,
                event_type=event_type,
                payload={
                    "skill_id": skill.skill_id,
                    "execution_id": exec_id,
                    "status": final_status.value,
                    "duration_ms": total_duration_ms,
                    "error": skill_errors[0] if skill_errors else None,
                },
            )

        return SkillExecutionResult(
            execution_id=exec_id,
            skill_id=skill.skill_id,
            version=skill.version,
            task_id=task_id,
            status=final_status,
            step_results=step_results,
            outputs=exported_outputs,
            errors=tuple(skill_errors),
            start_time=start_time,
            end_time=total_end,
            duration_ms=total_duration_ms,
        )

    def _find_adapter(
        self, capability_id: str, descriptor: CapabilityDescriptor | None
    ) -> BaseStepAdapter | None:
        """Find the registered capability adapter able to execute the capability."""
        for adapter in self.adapters:
            if adapter.can_handle(capability_id, descriptor):
                return adapter
        return None

    @staticmethod
    def _is_retryable_error(exc: BaseException) -> bool:
        """Determine whether an execution failure is transient and eligible for retry."""
        non_retryable_types = (
            ValueError,
            TypeError,
            KeyError,
            FileNotFoundError,
            FileExistsError,
            PermissionError,
            SkillValidationError,
            SkillSecurityViolationError,
        )
        if isinstance(exc, non_retryable_types):
            return False
        if isinstance(exc, SkillExecutionError) and exc.__cause__:
            return SkillEngine._is_retryable_error(exc.__cause__)
        msg = str(exc).lower()
        return not ("already exists and overwrite is false" in msg or "permission denied" in msg)

    @staticmethod
    def _is_step_safe_to_retry(
        step: SkillStep,
        desc: CapabilityDescriptor | None,
        resolved_params: dict[str, Any],
    ) -> bool:
        """Determine whether a step is safe to retry based on capability idempotency."""
        if desc is None:
            # Unknown operations default to no automatic retry for safety
            return False

        from docagent.capabilities.models import CapabilityCategory

        if desc.category in (CapabilityCategory.MODEL, CapabilityCategory.DOCUMENT_PIPELINE):
            return True

        if desc.category == CapabilityCategory.DOCUMENT_TOOL:
            # Read-only tools are intrinsically idempotent
            if desc.metadata.get("read_only", False):
                return True

            # Explicit non-idempotent flag strictly prohibits retry
            if desc.metadata.get("idempotent") is False:
                return False

            # Explicit idempotency key or metadata declaration grants retry eligibility
            if (
                desc.metadata.get("idempotent") is True
                or resolved_params.get("idempotency_key")
                or resolved_params.get("deduplication_id")
            ):
                return True

            # Write/export tools require both a deterministic destination and overwrite: true
            has_deterministic_target = bool(
                resolved_params.get("output_path")
                or (
                    isinstance(resolved_params.get("options"), dict)
                    and resolved_params["options"].get("output_path")
                )
            )
            options = resolved_params.get("options")
            has_overwrite = (
                isinstance(options, dict) and options.get("overwrite") is True
            ) or resolved_params.get("overwrite") is True

            return has_deterministic_target and has_overwrite

        return False
