"""Task Manager for DocAgent Agent Core.

Manages task creation, status transitions, progress updates, cancellation,
checkpoints, and event history retrieval while enforcing valid lifecycle states.
"""

from docagent.agent_core.domain import (
    StepStatus,
    Task,
    TaskCheckpoint,
    TaskContext,
    TaskEvent,
    TaskObjective,
    TaskPriority,
    TaskStatus,
    generate_uuid,
)
from docagent.observability.events import EventRecorder, EventTypes
from docagent.persistence.repository import TaskRepository


class TaskNotFoundError(KeyError):
    """Raised when an operation is requested on a non-existent task ID."""

    def __init__(self, task_id: str) -> None:
        super().__init__(f"Task not found: {task_id}")
        self.task_id = task_id


class TaskManager:
    """Manages task lifecycle, state transitions, progress, and history."""

    def __init__(
        self,
        repository: TaskRepository,
        event_recorder: EventRecorder | None = None,
    ) -> None:
        self.repository = repository
        self.events = event_recorder or EventRecorder(repository)

    def create_task(
        self,
        objective: TaskObjective,
        context: TaskContext | None = None,
        priority: TaskPriority = TaskPriority.NORMAL,
        task_id: str | None = None,
    ) -> Task:
        """Create and persist a new task in CREATED status."""
        task = Task(
            task_id=task_id or generate_uuid(),
            objective=objective,
            context=context or TaskContext(),
            priority=priority,
            status=TaskStatus.CREATED,
        )
        self.repository.save_task(task)
        self.events.record(
            task_id=task.task_id,
            event_type=EventTypes.TASK_CREATED,
            payload={"description": objective.description, "priority": priority.value},
        )
        return task

    def get_task(self, task_id: str) -> Task | None:
        """Retrieve task by its ID."""
        return self.repository.get_task(task_id)

    def get_task_or_raise(self, task_id: str) -> Task:
        """Retrieve task by its ID or raise TaskNotFoundError."""
        task = self.get_task(task_id)
        if not task:
            raise TaskNotFoundError(task_id)
        return task

    def accept_task(self, task_id: str) -> Task:
        """Transition task from CREATED to ACCEPTED status."""
        return self.update_status(
            task_id, TaskStatus.ACCEPTED, reason="Task accepted by Agent Core"
        )

    def update_status(
        self,
        task_id: str,
        new_status: TaskStatus,
        reason: str | None = None,
    ) -> Task:
        """Validate and transition task to a new status."""
        task = self.get_task_or_raise(task_id)
        old_status = task.status
        task.transition_to(new_status)
        self.repository.save_task(task)

        event_type_map = {
            TaskStatus.ACCEPTED: EventTypes.TASK_ACCEPTED,
            TaskStatus.RUNNING: EventTypes.TASK_RESUMED
            if old_status == TaskStatus.PAUSED
            else EventTypes.TASK_STARTED,
            TaskStatus.PAUSED: EventTypes.TASK_PAUSED,
            TaskStatus.CANCELLED: EventTypes.TASK_CANCELLED,
            TaskStatus.COMPLETED: EventTypes.TASK_COMPLETED,
            TaskStatus.FAILED: EventTypes.TASK_FAILED,
        }
        event_type = event_type_map.get(new_status, f"TASK_STATUS_{new_status.value}")

        self.events.record(
            task_id=task.task_id,
            event_type=event_type,
            payload={
                "from_status": old_status.value,
                "to_status": new_status.value,
                "reason": reason,
            },
        )
        return task

    def update_progress(self, task_id: str, progress_percent: float) -> Task:
        """Update task completion progress percentage (0.0 - 100.0)."""
        task = self.get_task_or_raise(task_id)
        task.progress_percent = max(0.0, min(100.0, progress_percent))
        self.repository.save_task(task)
        return task

    def cancel_task(self, task_id: str, reason: str | None = None) -> Task:
        """Cancel a task and all incomplete steps."""
        task = self.get_task_or_raise(task_id)
        task.transition_to(TaskStatus.CANCELLED)
        if task.plan:
            for step in task.plan.steps:
                if step.status not in (StepStatus.COMPLETED, StepStatus.FAILED, StepStatus.SKIPPED):
                    step.status = StepStatus.CANCELLED
            self.repository.save_plan(task.plan)

        self.repository.save_task(task)
        self.events.record(
            task_id=task_id,
            event_type=EventTypes.TASK_CANCELLED,
            payload={"reason": reason or "User requested cancellation"},
        )
        return task

    def list_tasks(
        self,
        status: TaskStatus | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Task]:
        """List tasks with optional status filter."""
        return self.repository.list_tasks(status=status, limit=limit, offset=offset)

    def get_task_events(self, task_id: str) -> list[TaskEvent]:
        """Retrieve chronological audit events for a task."""
        return self.repository.get_events(task_id)

    def save_checkpoint(
        self,
        task_id: str,
        description: str,
        step_id: str | None = None,
    ) -> TaskCheckpoint:
        """Create and persist a state snapshot checkpoint."""
        task = self.get_task_or_raise(task_id)
        snapshot = {
            "status": task.status.value,
            "progress_percent": task.progress_percent,
            "step_id": step_id,
            "plan_id": task.plan.plan_id if task.plan else None,
            "completed_steps": [
                s.step_id
                for s in (task.plan.steps if task.plan else [])
                if s.status == StepStatus.COMPLETED
            ],
        }
        checkpoint = TaskCheckpoint(
            task_id=task_id,
            step_id=step_id,
            state_snapshot=snapshot,
            description=description,
        )
        self.repository.save_checkpoint(checkpoint)
        self.events.record(
            task_id=task_id,
            event_type=EventTypes.CHECKPOINT_SAVED,
            payload={"checkpoint_id": checkpoint.checkpoint_id, "description": description},
        )
        return checkpoint

    def get_checkpoints(self, task_id: str) -> list[TaskCheckpoint]:
        """Retrieve all checkpoints for a task."""
        return self.repository.get_checkpoints(task_id)
