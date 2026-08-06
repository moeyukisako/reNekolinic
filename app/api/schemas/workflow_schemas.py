from datetime import datetime
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field


class WorkflowTaskResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    event_id: UUID
    task_type: str
    aggregate_type: str
    aggregate_id: UUID
    status: str
    priority: int
    audience_role: str
    assignee_id: UUID | None = None
    assignee_name: str | None = None
    due_at: datetime | None = None
    claimed_at: datetime | None = None
    resolved_at: datetime | None = None
    resolution_note: str | None = None
    created_at: datetime
    updated_at: datetime
    context: dict = Field(default_factory=dict)


class WorkflowTaskActionRequest(BaseModel):
    note: str | None = Field(default=None, max_length=500)
