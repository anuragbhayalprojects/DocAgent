"""Task Repository Interface for DocAgent Persistence.

Defines the abstract contract for persisting and retrieving tasks, plans,
step executions, checkpoints, and append-only task events.
"""

from abc import ABC, abstractmethod

from docagent.agent_core.domain import (
    PlanStep,
    StepExecution,
    StepStatus,
    Task,
    TaskCheckpoint,
    TaskEvent,
    TaskPlan,
    TaskStatus,
)


class TaskRepository(ABC):
    """Abstract repository contract for task state persistence."""

    @abstractmethod
    def save_task(self, task: Task) -> None:
        """Persist or update task state."""
        ...

    @abstractmethod
    def get_task(self, task_id: str) -> Task | None:
        """Retrieve task by its ID."""
        ...

    @abstractmethod
    def list_tasks(
        self,
        status: TaskStatus | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Task]:
        """List tasks with optional status filtering and pagination."""
        ...

    @abstractmethod
    def save_plan(self, plan: TaskPlan) -> None:
        """Persist or update an entire task plan and its steps."""
        ...

    @abstractmethod
    def get_plan_by_task_id(self, task_id: str) -> TaskPlan | None:
        """Retrieve the plan associated with a task."""
        ...

    @abstractmethod
    def update_step_status(
        self,
        step_id: str,
        status: StepStatus,
        retry_count: int = 0,
    ) -> None:
        """Update step execution status and retry counter."""
        ...

    @abstractmethod
    def save_step_execution(self, execution: StepExecution) -> None:
        """Record an individual step execution attempt."""
        ...

    @abstractmethod
    def save_step_completion(
        self,
        execution: StepExecution,
        step: PlanStep,
        event: TaskEvent | None = None,
    ) -> None:
        """Atomically persist step execution result, transition step to COMPLETED,

        and append completion event.
        """
        ...

    @abstractmethod
    def get_step_executions(self, step_id: str) -> list[StepExecution]:
        """Retrieve all execution history for a step."""
        ...

    @abstractmethod
    def save_event(self, event: TaskEvent) -> None:
        """Record an append-only task event."""
        ...

    @abstractmethod
    def get_events(self, task_id: str) -> list[TaskEvent]:
        """Retrieve all events recorded for a task, ordered by timestamp."""
        ...

    @abstractmethod
    def save_checkpoint(self, checkpoint: TaskCheckpoint) -> None:
        """Save a task execution checkpoint."""
        ...

    @abstractmethod
    def get_checkpoints(self, task_id: str) -> list[TaskCheckpoint]:
        """Retrieve all checkpoints for a task, ordered by timestamp."""
        ...

    @abstractmethod
    def get_latest_checkpoint(self, task_id: str) -> TaskCheckpoint | None:
        """Retrieve the most recent checkpoint for a task."""
        ...
