"""Human review: see the change, then approve, reject or ask for more."""

from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, StringConstraints
from sqlalchemy.orm import Session

from app.api.access import can_access, current_connection, get_run
from app.db.database import get_db
from app.models.agent_run import AgentRun
from app.models.task import Task
from app.schemas.agent_run import AgentRunResponse
from app.services import review_service
from app.services.agent_runner import request_stop, run_agent_task

router = APIRouter(prefix="/agent-runs", tags=["Review"])

Feedback = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=3, max_length=4000)
]


class Approval(BaseModel):
    changes_hash: str


class ChangeRequest(BaseModel):
    feedback: Feedback


def require_login(connection=Depends(current_connection)):
    if connection is None:
        raise HTTPException(401, "Connect GitHub first.")
    return connection


@router.get("/task/{task_id}", response_model=list[AgentRunResponse])
def get_task_runs(
    task_id: int,
    db: Session = Depends(get_db),
    connection=Depends(current_connection),
):
    """All runs of a task, newest first."""
    if db.get(Task, task_id) is None:
        raise HTTPException(404, "Task not found")
    runs = (
        db.query(AgentRun).filter(AgentRun.task_id == task_id)
        .order_by(AgentRun.id.desc()).all()
    )
    return [run for run in runs if can_access(run, connection)]


@router.post("/{run_id}/stop", status_code=202)
def stop(run: AgentRun = Depends(get_run)):
    if run.status != "running":
        raise HTTPException(409, f"This task is not running ({run.status}).")
    request_stop(run.id)
    return {"message": "Stopping after the current step."}


@router.post("/{run_id}/approve", response_model=AgentRunResponse)
def approve(
    data: Approval,
    run: AgentRun = Depends(get_run),
    connection=Depends(require_login),
    db: Session = Depends(get_db),
):
    return review_service.approve(db, run, connection, data.changes_hash)


@router.post("/{run_id}/reject", response_model=AgentRunResponse)
def reject(
    run: AgentRun = Depends(get_run),
    connection=Depends(require_login),
    db: Session = Depends(get_db),
):
    return review_service.reject(db, run, connection)


@router.post("/{run_id}/request-changes", response_model=AgentRunResponse)
def request_changes(
    data: ChangeRequest,
    background_tasks: BackgroundTasks,
    run: AgentRun = Depends(get_run),
    connection=Depends(require_login),
    db: Session = Depends(get_db),
):
    new_run = review_service.request_changes(
        db, run, connection, data.feedback
    )
    background_tasks.add_task(run_agent_task, new_run.task_id, new_run.id)
    return new_run
