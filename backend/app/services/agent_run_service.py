
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.agent_run import AgentRun
from app.models.task import Task
from app.schemas.agent_run import AgentRunCreate


def create_agent_run(db: Session, data: AgentRunCreate):
    task = db.query(Task).filter(
        Task.id == data.task_id
    ).first()

    if not task:
        raise HTTPException(404, "Task not found")

    run = AgentRun(
        task_id=data.task_id,
        agent_name=data.agent_name,
        input_data=data.input_data,
        status="running"
    )

    db.add(run)
    db.commit()
    db.refresh(run)
    return run


def get_agent_runs(db: Session):
    return db.query(AgentRun).all()


def get_agent_run(db: Session, run_id: int):
    run = db.query(AgentRun).filter(
        AgentRun.id == run_id
    ).first()

    if not run:
        raise HTTPException(404, "Agent run not found")

    return run


def complete_agent_run(db: Session, run_id: int, output_data: dict):
    run = get_agent_run(db, run_id)

    run.status = "completed"
    run.output_data = output_data
    run.completed_at = datetime.now(timezone.utc)

    db.commit()
    db.refresh(run)
    return run


def fail_agent_run(db: Session, run_id: int):
    run = get_agent_run(db, run_id)

    run.status = "failed"
    run.completed_at = datetime.now(timezone.utc)

    db.commit()
    db.refresh(run)
    return run
