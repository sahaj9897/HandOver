
from datetime import datetime
from pydantic import BaseModel, ConfigDict


class EventCreate(BaseModel):
    agent_run_id: int
    event_type: str
    description: str | None = None
    event_data: dict | None = None


class EventResponse(BaseModel):
    id: int
    agent_run_id: int
    event_type: str
    description: str | None
    event_data: dict | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
