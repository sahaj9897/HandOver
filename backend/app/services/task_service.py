
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.task import Task
from app.models.project import Project
from app.schemas.task import TaskCreate


def create_task(db: Session, data: TaskCreate):
    project = db.query(Project).filter(
        Project.id == data.project_id
    ).first()

    if not project:
        raise HTTPException(404, "Project not found")

    task = Task(
        project_id=data.project_id,
        title=data.title,
        description=data.description
    )

    db.add(task)
    db.commit()
    db.refresh(task)
    return task


def get_tasks(db: Session):
    return db.query(Task).all()


def get_task(db: Session, task_id: int):
    task = db.query(Task).filter(Task.id == task_id).first()

    if not task:
        raise HTTPException(404, "Task not found")

    return task


def get_project_tasks(db: Session, project_id: int):
    return db.query(Task).filter(
        Task.project_id == project_id
    ).all()


def update_task_status(db: Session, task_id: int, status: str):
    task = get_task(db, task_id)
    task.status = status

    db.commit()
    db.refresh(task)
    return task


def delete_task(db: Session, task_id: int):
    task = get_task(db, task_id)

    db.delete(task)
    db.commit()

    return {"message": "Task deleted successfully"}
