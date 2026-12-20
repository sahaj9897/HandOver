"""Who may see and decide about a run."""

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.database import get_db
from app.integration.github.connections import get_github_connection_by_session
from app.models.agent_run import AgentRun


def current_connection(request: Request, db: Session = Depends(get_db)):
    """The GitHub connection of this browser, or None."""
    token = request.cookies.get(settings.GITHUB_SESSION_COOKIE_NAME)
    return get_github_connection_by_session(db, token) if token else None


def run_owner(run: AgentRun):
    return (run.input_data or {}).get("github_user_id")


def can_access(run: AgentRun, connection) -> bool:
    """Runs started without a GitHub login have no owner."""
    owner = run_owner(run)
    return owner is None or (
        connection is not None and connection.github_user_id == owner
    )


def get_run(
    run_id: int,
    db: Session = Depends(get_db),
    connection=Depends(current_connection),
) -> AgentRun:
    run = db.get(AgentRun, run_id)
    # The same answer for "missing" and "not yours".
    if run is None or not can_access(run, connection):
        raise HTTPException(404, "Agent run not found")
    return run
