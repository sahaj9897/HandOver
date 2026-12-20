
import time
from datetime import datetime, timezone

from sqlalchemy.exc import SQLAlchemyError

from app.db.database import SessionLocal
from app.models.task import Task
from app.models.agent_run import AgentRun
from app.schemas.event import EventCreate
from app.services.event_service import create_event
from app.sandbox.manager import SandboxManager
from app.agents.graph import build_graph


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

        task = db.query(Task).filter(
            Task.id == task_id
        ).first()

        run = db.query(AgentRun).filter(
            AgentRun.id == run_id
        ).first()

        if not task or not run:
            raise ValueError("Task or AgentRun not found.")

        if not task.project:
            raise ValueError("Project not found for task.")

        project = task.project

        # Copy all required values before session closes.
        task_description = task.description or task.title
        repository_url = project.repository_url
        default_branch = project.default_branch
        run_input = dict(run.input_data or {})

        selected_branch = (
            run_input.get("repository_branch")
            or default_branch
        )

        task.status = "running"
        run.status = "running"

        create_event(
            db,
            EventCreate(
                agent_run_id=run.id,
                event_type="workflow_started",
                description="Agent workflow started.",
                event_data={},
            ),
        )

        return {
            "task": task_description,
            "repository_url": repository_url,
            "repository_branch": selected_branch,
            "retry_count": 0,
            "max_retries": 2,
        }

    return execute_db_operation(operation)


# --------------------------------------------------
# SAVE WORKFLOW RESULT
# --------------------------------------------------

def save_workflow_result(task_id, run_id, result):

    workspace_failed = (
        result.get("workspace_status") != "ready"
    )

    execution_failed = (
        result.get("execution_status") == "failed"
    )

    tests_failed = (
        result.get("tests_passed") is False
    )

    approval_failed = (
        result.get("is_approved") is False
    )

    task_failed = (
        workspace_failed
        or execution_failed
        or tests_failed
        or approval_failed
    )

    output_data = dict(result)

    def operation(db):

        task = db.query(Task).filter(
            Task.id == task_id
        ).first()

        run = db.query(AgentRun).filter(
            AgentRun.id == run_id
        ).first()

        if not task or not run:
            raise ValueError("Task or AgentRun not found.")

        if task_failed:
            final_status = "failed"
        elif result.get("verification_status") == "not_verified":
            final_status = "needs_review"
        else:
            final_status = "completed"

        run.status = final_status

        run.output_data = output_data
        run.completed_at = datetime.now(timezone.utc)

        task.status = final_status

        if task_failed:

            create_event(
                db,
                EventCreate(
                    agent_run_id=run.id,
                    event_type="workflow_failed",
                    description=(
                        "Agent workflow finished, but one or more "
                        "steps failed."
                    ),
                    event_data={
                        "workspace_status": result.get(
                            "workspace_status"
                        ),
                        "execution_status": result.get(
                            "execution_status"
                        ),
                        "tests_passed": result.get(
                            "tests_passed"
                        ),
                        "is_approved": result.get(
                            "is_approved"
                        ),
                    },
                ),
            )

        else:

            create_event(
                db,
                EventCreate(
                    agent_run_id=run.id,
                    event_type=f"workflow_{final_status}",
                    description=(
                        "Agent workflow completed successfully."
                        if final_status == "completed"
                        else "Code generated, but it could not be verified."
                    ),
                    event_data={},
                ),
            )

        return {
            "task_failed": task_failed,
            "sandbox_id": result.get("sandbox_id"),
        }

    return execute_db_operation(operation)


# --------------------------------------------------
# MARK WORKFLOW FAILED
# --------------------------------------------------

def mark_workflow_failed(task_id, run_id, error):

    def operation(db):

        run = db.query(AgentRun).filter(
            AgentRun.id == run_id
        ).first()

        task = db.query(Task).filter(
            Task.id == task_id
        ).first()

        if run:

            run.status = "failed"
            run.output_data = {
                "error": str(error)
            }
            run.completed_at = datetime.now(timezone.utc)

            create_event(
                db,
                EventCreate(
                    agent_run_id=run.id,
                    event_type="workflow_failed",
                    description=(
                        f"Agent workflow failed: {str(error)}"
                    ),
                    event_data={
                        "error": str(error)
                    },
                ),
            )

        if task:
            task.status = "failed"

    try:
        execute_db_operation(operation)

    except Exception as db_error:
        print(
            "CRITICAL: Could not save workflow failure "
            f"to database: {db_error}"
        )


# --------------------------------------------------
# SANDBOX CLEANUP
# --------------------------------------------------

def cleanup_sandbox(sandbox_id):

    if not sandbox_id:
        return

    try:

        SandboxManager().terminate_sandbox(sandbox_id)

        print(
            f"Sandbox {sandbox_id} terminated successfully."
        )

    except Exception as exc:

        print(
            f"Sandbox cleanup warning: {exc}"
        )


# --------------------------------------------------
# MAIN BACKGROUND RUNNER
# --------------------------------------------------

def run_agent_task(task_id: int, run_id: int):

    sandbox_id = None

    try:

        # ------------------------------------------
        # STEP 1: Read task data and close DB session
        # ------------------------------------------

        initial_state = mark_workflow_started(
            task_id,
            run_id,
        )

        # ------------------------------------------
        # STEP 2: Execute LangGraph WITHOUT DB session
        # ------------------------------------------

        graph = build_graph()

        result = graph.invoke(initial_state)

        sandbox_id = result.get("sandbox_id")

        # ------------------------------------------
        # STEP 3: Save result using a fresh DB session
        # ------------------------------------------

        save_workflow_result(
            task_id,
            run_id,
            result,
        )

        print(
            f"Workflow for task {task_id} finished. "
            f"Status: {result.get('final_response', 'Finished')}"
        )

    except Exception as exc:

        print(
            f"Workflow error for task {task_id}: {exc}"
        )

        mark_workflow_failed(
            task_id,
            run_id,
            exc,
        )

    finally:

        # ------------------------------------------
        # STEP 4: Clean up Docker sandbox
        # ------------------------------------------

        cleanup_sandbox(sandbox_id)
