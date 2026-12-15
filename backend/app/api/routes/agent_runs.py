
from fastapi import APIRouter, Depends, Body
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.schemas.agent_run import AgentRunCreate, AgentRunResponse
from app.services import agent_run_service

router = APIRouter(
    prefix="/agent-runs",
    tags=["Agent Runs"]
)


@router.post("/", response_model=AgentRunResponse)
def create_agent_run(
    data: AgentRunCreate,
    db: Session = Depends(get_db)
):
    return agent_run_service.create_agent_run(db, data)


@router.get("/", response_model=list[AgentRunResponse])
def get_agent_runs(db: Session = Depends(get_db)):
    return agent_run_service.get_agent_runs(db)


@router.get("/{run_id}", response_model=AgentRunResponse)
def get_agent_run(
    run_id: int,
    db: Session = Depends(get_db)
):
    return agent_run_service.get_agent_run(db, run_id)


@router.patch("/{run_id}/complete", response_model=AgentRunResponse)
def complete_agent_run(
    run_id: int,
    output_data: dict = Body(...),
    db: Session = Depends(get_db)
):
    return agent_run_service.complete_agent_run(
        db, run_id, output_data
    )


@router.patch("/{run_id}/fail", response_model=AgentRunResponse)
def fail_agent_run(
    run_id: int,
    db: Session = Depends(get_db)
):
    return agent_run_service.fail_agent_run(db, run_id)
