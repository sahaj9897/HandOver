
from datetime import datetime
from pydantic import BaseModel, ConfigDict, field_validator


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

    @field_validator("input_data", "output_data")
    @classmethod
    def hide_private_keys(cls, value):
        """Keys that start with "_" are for the backend only."""
        if value is None:
            return None
        return {k: v for k, v in value.items() if not k.startswith("_")}
