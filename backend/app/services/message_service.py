
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.message import Message
from app.models.task import Task
from app.schemas.message import MessageCreate


def create_message(db: Session, data: MessageCreate):
    task = db.query(Task).filter(
        Task.id == data.task_id
    ).first()

    if not task:
        raise HTTPException(404, "Task not found")

    message = Message(
        task_id=data.task_id,
        sender_type=data.sender_type,
        content=data.content
    )

    db.add(message)
    db.commit()
    db.refresh(message)
    return message


def get_task_messages(db: Session, task_id: int):
    task = db.query(Task).filter(Task.id == task_id).first()

    if not task:
        raise HTTPException(404, "Task not found")

    return (
        db.query(Message)
        .filter(Message.task_id == task_id)
        .order_by(Message.created_at.asc(), Message.id.asc())
        .all()
    )


def delete_message(db: Session, message_id: int):
    message = db.query(Message).filter(
        Message.id == message_id
    ).first()

    if not message:
        raise HTTPException(404, "Message not found")

    db.delete(message)
    db.commit()

    return {"message": "Message deleted successfully"}
