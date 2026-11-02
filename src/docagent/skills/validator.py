"""Static Validator and DAG Planner for Declarative Skills (Milestone 2F.2).

Performs strict pre-execution validation of skill definitions, DAG dependencies,
topological ordering, parameter expressions, and capability constraints.
"""

from __future__ import annotations

import logging
from collections import defaultdict, deque
from typing import Any

from docagent.agent_governance.autonomy import AutonomyLevel
from docagent.skills.exceptions import (
    SkillDependencyError,
    SkillSecurityViolationError,
    SkillValidationError,
)
from docagent.skills.expression import (
    extract_expression_references,
    parse_path_tokens,
)
from docagent.skills.models import SkillDefinition, SkillStep

logger = logging.getLogger("docagent.skills.validator")


class SkillValidator:
    """Validates declarative SkillDefinitions before registration or execution."""

    def __init__(self, catalog: Any | None = None) -> None:
        self.catalog = catalog

    def validate(
        self,
        skill: SkillDefinition,
        raise_on_error: bool = True,
    ) -> list[str]:
        """Perform comprehensive static validation across all 14 mandatory checks."""
        errors: list[str] = []

        # 1. Autonomy Tier Constraints & Prohibited Elevations (ADR-0012, Constitution)
        if skill.autonomy_level == AutonomyLevel.LEVEL_3:
            errors.append(
                f"Security violation: Skill '{skill.skill_id}' requests Autonomy Level 3, "
                "which is strictly disabled in the initial POC."
            )

        # 2. Step ID Uniqueness & Verification
        if not skill.steps:
            errors.append(f"Skill '{skill.skill_id}' must define at least one step.")

        step_ids: set[str] = set()
        for step in skill.steps:
            if step.step_id in step_ids:
                errors.append(f"Duplicate step ID '{step.step_id}' in skill '{skill.skill_id}'.")
            step_ids.add(step.step_id)

        # 3. Step Capability Verification
        for step in skill.steps:
            if "shell" in step.capability_id.lower() or "exec" in step.capability_id.lower():
                errors.append(
                    f"Security violation in step '{step.step_id}': "
                    f"Prohibited capability '{step.capability_id}'."
                )

            if self.catalog:
                desc = self.catalog.get_descriptor(step.capability_id)
                if desc is None:
                    errors.append(
                        f"Step '{step.step_id}' references unknown capability "
                        f"'{step.capability_id}' not registered in CapabilityCatalog."
                    )
                else:
                    if desc.autonomy_level == AutonomyLevel.LEVEL_3:
                        errors.append(
                            f"Security violation: Step '{step.step_id}' capability "
                            f"'{step.capability_id}' requires Autonomy Level 3 (prohibited)."
                        )
                    # Validate step parameters against capability input_schema
                    if desc.input_schema and isinstance(desc.input_schema, dict):
                        required_props = desc.input_schema.get("required") or ()
                        for req_prop in required_props:
                            if req_prop not in step.parameters:
                                errors.append(
                                    f"Step '{step.step_id}' missing required parameter "
                                    f"'{req_prop}' for capability '{step.capability_id}'."
                                )

        # 4. Dependency Reference Validity
        for step in skill.steps:
            for dep in step.depends_on:
                if dep == step.step_id:
                    errors.append(f"Step '{step.step_id}' cannot depend on itself.")
                elif dep not in step_ids:
                    errors.append(f"Step '{step.step_id}' depends on unknown step '{dep}'.")

        # 5. DAG Cycle Detection and Topological Sort
        ordered_steps: list[SkillStep] = []
        try:
            ordered_steps = self.topological_sort(skill.steps)
        except SkillDependencyError as e:
            errors.append(str(e))
        step_order = {s.step_id: idx for idx, s in enumerate(ordered_steps)}

        # 6. Parameter Expression Validation against Inputs and Steps
        declared_inputs = set(skill.inputs.keys())
        for step in skill.steps:
            refs = extract_expression_references(step.parameters)
            for ref in refs:
                try:
                    tokens = parse_path_tokens(ref)
                except Exception as e:
                    errors.append(f"Step '{step.step_id}' parameter expression syntax error: {e}")
                    continue

                if not tokens:
                    continue

                root = str(tokens[0])
                if root == "inputs":
                    if len(tokens) < 2:
                        errors.append(
                            f"Step '{step.step_id}' has incomplete input expression '${{{ref}}}'."
                        )
                    else:
                        input_param = str(tokens[1])
                        if input_param not in declared_inputs:
                            errors.append(
                                f"Step '{step.step_id}' references input '${{{ref}}}' "
                                "not declared in skill inputs."
                            )
                elif root == "steps":
                    if len(tokens) < 3 or tokens[2] != "output":
                        errors.append(
                            f"Step '{step.step_id}' has malformed step expression '${{{ref}}}'. "
                            "Must be '${steps.<step_id>.output...}'."
                        )
                    else:
                        target_step_id = str(tokens[1])
                        if target_step_id not in step_ids:
                            errors.append(
                                f"Step '{step.step_id}' references non-existent step '${{{ref}}}'."
                            )
                        elif target_step_id == step.step_id:
                            errors.append(
                                f"Step '{step.step_id}' cannot reference its own output "
                                f"'${{{ref}}}'."
                            )
                        elif step_order and step_order.get(target_step_id, 0) >= step_order.get(
                            step.step_id, 0
                        ):
                            errors.append(
                                f"Step '{step.step_id}' references future or concurrent step "
                                f"'{target_step_id}' output '${{{ref}}}'. "
                                "References must point to preceding dependency steps."
                            )
                else:
                    errors.append(
                        f"Security violation: Step '{step.step_id}' expression '${{{ref}}}' "
                        f"uses unauthorized root '{root}'."
                    )

        # 7. Output References Validation
        for out_name, out_def in skill.outputs.items():
            refs = extract_expression_references(out_def.source)
            for ref in refs:
                tokens = parse_path_tokens(ref)
                if not tokens or tokens[0] != "steps" or len(tokens) < 3 or tokens[2] != "output":
                    errors.append(
                        f"Output '{out_name}' source '${{{ref}}}' must reference valid step output "
                        "('${steps.<step_id>.output...}')."
                    )
                else:
                    target_step_id = str(tokens[1])
                    if target_step_id not in step_ids:
                        errors.append(
                            f"Output '{out_name}' references non-existent step '{target_step_id}'."
                        )

        if errors and raise_on_error:
            if any("Security violation" in err for err in errors):
                raise SkillSecurityViolationError(
                    f"Security validation failed for skill '{skill.skill_id}':\n- "
                    + "\n- ".join(errors)
                )
            raise SkillValidationError(
                f"Static validation failed for skill '{skill.skill_id}':\n- " + "\n- ".join(errors)
            )

        return errors

    @staticmethod
    def topological_sort(steps: tuple[SkillStep, ...] | list[SkillStep]) -> list[SkillStep]:
        """Compute strict topological ordering of steps using Kahn's algorithm.

        Raises SkillDependencyError if cycles are detected.
        """
        step_map: dict[str, SkillStep] = {s.step_id: s for s in steps}
        in_degree: dict[str, int] = {s.step_id: 0 for s in steps}
        adj_list: dict[str, list[str]] = defaultdict(list)

        for step in steps:
            for dep in step.depends_on:
                if dep in step_map:
                    adj_list[dep].append(step.step_id)
                    in_degree[step.step_id] += 1

        queue: deque[str] = deque([sid for sid, deg in in_degree.items() if deg == 0])
        ordered_ids: list[str] = []

        while queue:
            curr = queue.popleft()
            ordered_ids.append(curr)

            for neighbor in adj_list[curr]:
                in_degree[neighbor] -= 1
                if in_degree[neighbor] == 0:
                    queue.append(neighbor)

        if len(ordered_ids) < len(steps):
            cycle_nodes = [sid for sid, deg in in_degree.items() if deg > 0]
            raise SkillDependencyError(
                f"Cyclic dependency detected involving steps: {sorted(cycle_nodes)}"
            )

        return [step_map[sid] for sid in ordered_ids]
