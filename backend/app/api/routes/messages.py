
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.schemas.message import MessageCreate, MessageResponse
from app.services import message_service

router = APIRouter(
    prefix="/messages",
    tags=["Messages"]
)


@router.post("/", response_model=MessageResponse)
def create_message(
    data: MessageCreate,
    db: Session = Depends(get_db)
):
    return message_service.create_message(db, data)


@router.get("/task/{task_id}", response_model=list[MessageResponse])
def get_task_messages(
    task_id: int,
    db: Session = Depends(get_db)
):
    return message_service.get_task_messages(db, task_id)


@router.delete("/{message_id}")
def delete_message(
    message_id: int,
    db: Session = Depends(get_db)
):
    return message_service.delete_message(db, message_id)
