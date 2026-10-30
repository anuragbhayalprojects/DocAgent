"""DocAgent Agent Core.

Sole autonomous planner and orchestrator.
Responsibilities:
- Interprets user intent
- Plans and assembles context
- Selects skills, tools, and models
- Executes bounded execution loop
- Evaluates results, replans within limits, and verifies completion criteria
"""

from docagent.agent_core.domain import (
    InvalidStateTransitionError,
    PlanStep,
    StepExecution,
    StepStatus,
    Task,
    TaskCheckpoint,
    TaskContext,
    TaskError,
    TaskEvent,
    TaskObjective,
    TaskPlan,
    TaskPriority,
    TaskResult,
    TaskStatus,
)

__all__ = [
    "InvalidStateTransitionError",
    "PlanStep",
    "StepExecution",
    "StepStatus",
    "Task",
    "TaskCheckpoint",
    "TaskContext",
    "TaskError",
    "TaskEvent",
    "TaskObjective",
    "TaskPlan",
    "TaskPriority",
    "TaskResult",
    "TaskStatus",
]
