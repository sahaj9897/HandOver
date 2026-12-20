
import time
import uuid
from datetime import datetime, timezone

from sqlalchemy.exc import SQLAlchemyError

from app.db.database import SessionLocal
from app.models.task import Task
from app.models.agent_run import AgentRun
from app.schemas.event import EventCreate
from app.services.event_service import create_event
from app.agents.graph import build_graph
from app.agents.nodes import get_sandbox_manager
from app.integration.github.connections import get_valid_github_access_token
from app.models.github_connections import GitHubConnection


# --------------------------------------------------
# DATABASE HELPER
# --------------------------------------------------

def execute_db_operation(operation, retries=3):
    """
    Execute a database operation using a fresh session.
    Retry temporary database failures.
    """

    last_error = None

    for attempt in range(retries):

        db = SessionLocal()

        try:
            result = operation(db)
            db.commit()
            return result

        except SQLAlchemyError as exc:
            db.rollback()
            last_error = exc

            if attempt < retries - 1:
                wait_time = 2 ** attempt
                print(
                    f"Database operation failed. "
                    f"Retrying in {wait_time} seconds..."
                )
                time.sleep(wait_time)

        except Exception:
            db.rollback()
            raise

        finally:
            db.close()

    raise RuntimeError(
        f"Database operation failed after {retries} attempts: "
        f"{last_error}"
    )


# --------------------------------------------------
# START WORKFLOW
# --------------------------------------------------

def mark_workflow_started(task_id, run_id):

    def operation(db):
        task = db.get(Task, task_id)
        run = db.get(AgentRun, run_id)

        if not task or not run:
            raise ValueError("Task or AgentRun not found.")

        run_input = run.input_data or {}
        task.status = run.status = "running"

        state = {
            "task": run_input.get("task") or task.description or task.title,
            "sandbox_id": f"run-{uuid.uuid4().hex[:16]}",
            "repository_url": task.project.repository_url,
            "repository_branch": (
                run_input.get("repository_branch")
                or task.project.default_branch
            ),
        }

        # "Request changes" continues from the earlier run's patch.
        if run_input.get("previous_run_id"):
            previous = db.get(AgentRun, run_input["previous_run_id"])
            state["previous_patch"] = previous.output_data.get("_patch", "")
            state["user_feedback"] = run_input["feedback"]

        # Private repositories need the user's own token.
        token = None
        if run_input.get("_connection_id"):
            connection = db.get(GitHubConnection, run_input["_connection_id"])
            if connection:
                token = get_valid_github_access_token(db, connection)

        return state, token

    return execute_db_operation(operation)


# --------------------------------------------------
# PROGRESS EVENTS
# --------------------------------------------------

class TaskStopped(Exception):
    """The user pressed Stop."""


_stop_requests: set[int] = set()


def request_stop(run_id: int):
    """Works because the tasks run inside this backend process."""
    _stop_requests.add(run_id)


def event_writer(run_id):

    def check():
        if run_id in _stop_requests:
            raise TaskStopped()

    def emit(event_type, description, event_data=None):
        try:
            with SessionLocal() as db:
                create_event(db, EventCreate(
                    agent_run_id=run_id,
                    event_type=event_type,
                    description=str(description).replace("\x00", "")[:2000],
                    event_data=event_data,
                ))
        except Exception as exc:
            # Progress is nice to have. It must not stop the task.
            print(f"Could not save an event: {exc}")
        check()

    emit.check = check
    return emit


# --------------------------------------------------
# SAVE WORKFLOW RESULT
# --------------------------------------------------

def finish_run(task_id, run_id, status, output_data):

    def operation(db):
        task = db.get(Task, task_id)
        run = db.get(AgentRun, run_id)

        if not task or not run:
            raise ValueError("Task or AgentRun not found.")

        task.status = run.status = status
        run.output_data = output_data
        run.completed_at = datetime.now(timezone.utc)

    execute_db_operation(operation)


def recover_runs():
    """Called at startup: nothing can still be running."""

    def operation(db):
        for run in db.query(AgentRun).filter(
            AgentRun.status.in_(("running", "publishing"))
        ):
            if run.status == "publishing":
                run.status = "awaiting_approval"
            else:
                run.status = run.task.status = "failed"
                run.output_data = {
                    "final_response": "The backend restarted while this task "
                    "was running. Start it again.",
                }
                run.completed_at = datetime.now(timezone.utc)

    try:
        execute_db_operation(operation)
    except Exception as exc:
        print(f"Could not recover interrupted runs: {exc}")


# --------------------------------------------------
# MAIN BACKGROUND RUNNER
# --------------------------------------------------

def run_agent_task(task_id: int, run_id: int):
    emit = event_writer(run_id)
    sandbox_id = None

    try:
        state, token = mark_workflow_started(task_id, run_id)
        sandbox_id = state["sandbox_id"]
        emit("workflow_started", "Task started.")

        final = build_graph().invoke(state, config={
            "recursion_limit": 60,
            # The token stays here. It is never part of the saved state.
            "configurable": {"emit": emit, "access_token": token},
        })

        result = final["result"]
        finish_run(task_id, run_id, result["outcome"], result)
        emit(f"workflow_{result['outcome']}", result["final_response"])

    except TaskStopped:
        _stop_requests.discard(run_id)
        finish_run(task_id, run_id, "stopped", {
            "final_response": "You stopped this task. Nothing was published.",
        })
        emit("workflow_stopped", "Stopped.")

    except Exception as exc:
        print(f"Workflow error for task {task_id}: {exc}")
        message = str(exc)[:2000]

        try:
            finish_run(task_id, run_id, "failed", {
                "error": message,
                "final_response": f"The task stopped with an error: {message}",
            })
        except Exception as db_error:
            print(f"CRITICAL: could not save the failure: {db_error}")

        emit("workflow_failed", message)

    finally:
        _stop_requests.discard(run_id)
        if sandbox_id:
            try:
                get_sandbox_manager().terminate_sandbox(sandbox_id)
            except Exception as exc:
                print(f"Sandbox cleanup warning: {exc}")
