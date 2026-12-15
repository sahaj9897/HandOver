
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.schemas.event import EventCreate, EventResponse
from app.services import event_service

router = APIRouter(
    prefix="/events",
    tags=["Events"]
)


@router.post("/", response_model=EventResponse)
def create_event(
    data: EventCreate,
    db: Session = Depends(get_db)
):
    return event_service.create_event(db, data)


@router.get("/agent-run/{run_id}", response_model=list[EventResponse])
def get_agent_run_events(
    run_id: int,
    db: Session = Depends(get_db)
):
    return event_service.get_agent_run_events(db, run_id)
