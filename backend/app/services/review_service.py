from datetime import datetime, timezone
from urllib.parse import urlparse

from fastapi import HTTPException
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.integration.github.client import GitHubAPIError
from app.integration.github.connections import get_valid_github_access_token
from app.integration.github.publisher import GitHubPublisher
from app.models.agent_run import AgentRun
from app.models.event import Event
from app.sandbox.git_workspace import hash_files

WAITING = "awaiting_approval"


def _claim(db: Session, run: AgentRun, new_status: str):
    """Change the status once, even if two requests arrive together."""
    claimed = db.execute(
        update(AgentRun)
        .where(AgentRun.id == run.id, AgentRun.status == WAITING)
        .values(status=new_status)
    ).rowcount
    db.commit()
    db.refresh(run)
    if not claimed:
        raise HTTPException(
            409, f"This change is not waiting for a decision ({run.status})."
        )


def _finish(db, run, connection, status, text, **details):
    run.status = status
    run.task.status = status
    run.output_data = {
        **run.output_data,
        "decision": {
            "status": status, "by": connection.github_username,
            "at": datetime.now(timezone.utc).isoformat(), **details,
        },
    }
    db.add(Event(
        agent_run_id=run.id, event_type=status, description=text,
        event_data=details or None,
    ))
    db.commit()
    db.refresh(run)
    return run


def approve(db: Session, run: AgentRun, connection, changes_hash: str):
    output = run.output_data or {}
    files = output.get("_files")

    if run.status != WAITING or not files:
        raise HTTPException(
            409, f"This change is not waiting for a decision ({run.status})."
        )

    # Publish exactly what the user saw, or nothing.
    if changes_hash != output["changes_hash"] or hash_files(files) != changes_hash:
        raise HTTPException(
            409, "The change is different from the one you reviewed. Reload it."
        )

    _claim(db, run, "publishing")

    try:
        path = urlparse(output["repository_url"]).path.strip("/")
        owner, repo = path.removesuffix(".git").split("/")
        title = run.task.title.splitlines()[0][:100]
        published = GitHubPublisher(
            get_valid_github_access_token(db, connection), owner, repo,
        ).publish(
            output["base_commit"],
            output["repository_branch"],
            f"handover/task-{run.task_id}-run-{run.id}",
            files, title, pull_request_body(run, connection),
        )
    except Exception as exc:
        # Nothing is lost: the user can approve again.
        run.status = WAITING
        db.add(Event(
            agent_run_id=run.id, event_type="publish_failed",
            description=str(exc)[:1000],
        ))
        db.commit()
        known = isinstance(exc, (GitHubAPIError, RuntimeError))
        raise HTTPException(
            502, str(exc) if known else "Publishing to GitHub failed."
        ) from exc

    return _finish(
        db, run, connection, "published",
        f"Approved by {connection.github_username}. Pull request created.",
        **published,
    )


def reject(db: Session, run: AgentRun, connection):
    _claim(db, run, "rejected")
    return _finish(
        db, run, connection, "rejected",
        f"Rejected by {connection.github_username}. Nothing was published.",
    )


def request_changes(db: Session, run: AgentRun, connection, feedback: str):
    _claim(db, run, "changes_requested")

    source = run.input_data or {}
    new_run = AgentRun(
        task_id=run.task_id, agent_name=run.agent_name, status="running",
        input_data={
            "task": source.get("task"),
            "repository_branch": source.get("repository_branch"),
            "github_user_id": connection.github_user_id,
            "_connection_id": connection.id,
            "feedback": feedback,
            "previous_run_id": run.id,
        },
    )
    db.add(new_run)
    _finish(
        db, run, connection, "changes_requested",
        f"{connection.github_username} asked for changes: {feedback}",
    )
    run.task.status = "running"
    db.commit()
    db.refresh(new_run)
    return new_run


MARKS = {"passed": "✅", "failed": "❌", "preexisting": "⚠️",
         "incomplete": "❔", "skipped": "➖"}


def pull_request_body(run: AgentRun, connection) -> str:
    output = run.output_data
    lines = [
        output.get("summary") or "Change made by HandOver.", "",
        "**Task**", "",
        "> " + (run.task.description or run.task.title)[:1500]
        .replace("\n", "\n> "), "",
        f"**Verification: {output.get('verification_status')}**", "",
        output.get("verification_reason") or "", "",
    ]
    lines += [
        f"- {MARKS.get(c['status'], '')} {c['name']}: {c['status']}"
        for c in output.get("checks", [])
    ]
    lines += ["", f"Made by HandOver and approved by {connection.github_username}."]
    # Stop "@name" in task text from notifying people.
    return "\n".join(lines).replace("@", "@\u200b")
