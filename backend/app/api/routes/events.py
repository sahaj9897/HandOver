
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.access import get_run
from app.db.database import get_db
from app.models.agent_run import AgentRun
from app.schemas.event import EventResponse
from app.services import event_service

router = APIRouter(
    prefix="/events",
    tags=["Events"]
)


@router.get("/agent-run/{run_id}", response_model=list[EventResponse])
def get_agent_run_events(
    run: AgentRun = Depends(get_run),
    db: Session = Depends(get_db),
):
    return event_service.get_agent_run_events(db, run.id)
