
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.event import Event
from app.models.agent_run import AgentRun
from app.schemas.event import EventCreate


def create_event(db: Session, data: EventCreate):
    run = db.query(AgentRun).filter(
        AgentRun.id == data.agent_run_id
    ).first()

    if not run:
        raise HTTPException(404, "Agent run not found")

    event = Event(
        agent_run_id=data.agent_run_id,
        event_type=data.event_type,
        description=data.description,
        event_data=data.event_data
    )

    db.add(event)
    db.commit()
    db.refresh(event)
    return event


def get_agent_run_events(db: Session, run_id: int):
    run = db.query(AgentRun).filter(
        AgentRun.id == run_id
    ).first()

    if not run:
        raise HTTPException(404, "Agent run not found")

    return (
        db.query(Event)
        .filter(Event.agent_run_id == run_id)
        .order_by(Event.created_at.asc(), Event.id.asc())
        .all()
    )
