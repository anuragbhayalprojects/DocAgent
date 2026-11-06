"""
DocAgent Workflows Subsystem (Phase 2A).

Provides a modular, deterministic, governed Workflow Engine and DAG Compiler.
Compiles declarative workflow schemas directly into AgentCore TaskPlan DAGs.

Public Exports:
- WorkflowDefinition, StepDefinition, ExecutionPolicy, RetryPolicy, TimeoutPolicy, FailurePolicy
- WorkflowStatus, WorkflowStepStatus, FailureAction, CapabilityClassification, SideEffectClassification
- DAGCompiler, CompiledWorkflow, WorkflowCompilationError
- StepRegistry, StepRegistration, get_default_step_registry
- WorkflowEngine, WorkflowExecutionContext, GovernedWorkflowStepExecutor
"""

from docagent.workflows.compiler import (
    CompiledWorkflow,
    DAGCompiler,
    WorkflowCompilationError,
)
from docagent.workflows.contracts import (
    CapabilityClassification,
    ExecutionPolicy,
    FailureAction,
    FailurePolicy,
    RetryPolicy,
    SideEffectClassification,
    StepDefinition,
    TimeoutPolicy,
    WorkflowDefinition,
    WorkflowStatus,
    WorkflowStepStatus,
)
from docagent.workflows.execution import (
    GovernedWorkflowStepExecutor,
    WorkflowEngine,
    WorkflowExecutionContext,
)
from docagent.workflows.registry import (
    DuplicateStepRegistrationError,
    StepRegistration,
    StepRegistry,
    UnregisteredStepTypeError,
    get_default_step_registry,
)

__all__ = [
    "CapabilityClassification",
    "CompiledWorkflow",
    "DAGCompiler",
    "DuplicateStepRegistrationError",
    "ExecutionPolicy",
    "FailureAction",
    "FailurePolicy",
    "GovernedWorkflowStepExecutor",
    "RetryPolicy",
    "SideEffectClassification",
    "StepDefinition",
    "StepRegistration",
    "StepRegistry",
    "TimeoutPolicy",
    "UnregisteredStepTypeError",
    "WorkflowCompilationError",
    "WorkflowDefinition",
    "WorkflowEngine",
    "WorkflowExecutionContext",
    "WorkflowStatus",
    "WorkflowStepStatus",
    "get_default_step_registry",
]
