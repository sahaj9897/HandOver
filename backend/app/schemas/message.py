
from datetime import datetime
from pydantic import BaseModel, ConfigDict


class MessageCreate(BaseModel):
    task_id: int
    sender_type: str
    content: str


class MessageResponse(BaseModel):
    id: int
    task_id: int
    sender_type: str
    content: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
