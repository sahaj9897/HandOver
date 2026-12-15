
from datetime import datetime
from pydantic import BaseModel, ConfigDict


class AgentRunCreate(BaseModel):
    task_id: int
    agent_name: str
    input_data: dict | None = None


class AgentRunResponse(BaseModel):
    id: int
    task_id: int
    agent_name: str
    status: str
    input_data: dict | None
    output_data: dict | None
    started_at: datetime
    completed_at: datetime | None

    model_config = ConfigDict(from_attributes=True)
