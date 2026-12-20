
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.access import can_access, current_connection, get_run
from app.db.database import get_db
from app.models.agent_run import AgentRun
from app.schemas.agent_run import AgentRunResponse
from app.services import agent_run_service

router = APIRouter(
    prefix="/agent-runs",
    tags=["Agent Runs"]
)


@router.get("/", response_model=list[AgentRunResponse])
def get_agent_runs(
    db: Session = Depends(get_db),
    connection=Depends(current_connection),
):
    return [
        run for run in agent_run_service.get_agent_runs(db)
        if can_access(run, connection)
    ]


@router.get("/{run_id}", response_model=AgentRunResponse)
def get_agent_run(run: AgentRun = Depends(get_run)):
    return run
