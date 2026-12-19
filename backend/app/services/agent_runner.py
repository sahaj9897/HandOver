from datetime import datetime, timezone

from app.db.database import SessionLocal
from app.models.task import Task
from app.models.agent_run import AgentRun
from app.schemas.event import EventCreate
from app.services.event_service import create_event
from app.sandbox.manager import SandboxManager
from app.agents.graph import build_graph


def run_agent_task(task_id: int, run_id: int):
    db = SessionLocal()

    try:
        task = db.query(Task).filter(Task.id == task_id).first()
        run = db.query(AgentRun).filter(AgentRun.id == run_id).first()

        if not task or not run:
            return

        project = task.project

        task.status = "running"
        run.status = "running"
        db.commit()

        create_event(
            db,
            EventCreate(
                agent_run_id=run.id,
                event_type="workflow_started",
                description="Agent workflow started.",
                event_data={},
            ),
        )

        # Get the branch selected on the frontend.
        run_input = run.input_data or {}

        selected_branch = (
            run_input.get("repository_branch")
            or project.default_branch
        )

        # Initial state passed into LangGraph.
        initial_state = {
            "task": task.description or task.title,
            "repository_url": project.repository_url,
            "repository_branch": selected_branch,
            "retry_count": 0,
            "max_retries": 2,
        }

        graph = build_graph()
        result = graph.invoke(initial_state)

        workspace_failed = result.get("workspace_status") != "ready"
        execution_failed = result.get("execution_status") == "failed"
        tests_failed = result.get("tests_passed") is False
        approval_failed = result.get("is_approved") is False

        task_failed = (
            workspace_failed
            or execution_failed
            or tests_failed
            or approval_failed
        )

        output_data = dict(result)

        run.status = "failed" if task_failed else "completed"
        run.output_data = output_data
        run.completed_at = datetime.now(timezone.utc)

        task.status = "failed" if task_failed else "completed"

        db.commit()

        # Clean up the Docker sandbox after workflow completion.
        sandbox_id = result.get("sandbox_id")

        if sandbox_id:
            try:
                SandboxManager().terminate_sandbox(sandbox_id)
            except Exception as exc:
                print(f"Sandbox cleanup warning: {exc}")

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
                        "workspace_status": result.get("workspace_status"),
                        "execution_status": result.get("execution_status"),
                        "tests_passed": result.get("tests_passed"),
                        "is_approved": result.get("is_approved"),
                    },
                ),
            )
        else:
            create_event(
                db,
                EventCreate(
                    agent_run_id=run.id,
                    event_type="workflow_completed",
                    description="Agent workflow completed successfully.",
                    event_data={},
                ),
            )

    except Exception as exc:
        db.rollback()

        run = (
            db.query(AgentRun)
            .filter(AgentRun.id == run_id)
            .first()
        )

        task = (
            db.query(Task)
            .filter(Task.id == task_id)
            .first()
        )

        if run:
            run.status = "failed"
            run.output_data = {"error": str(exc)}
            run.completed_at = datetime.now(timezone.utc)

        if task:
            task.status = "failed"

        db.commit()

        if run:
            create_event(
                db,
                EventCreate(
                    agent_run_id=run.id,
                    event_type="workflow_failed",
                    description=f"Agent workflow failed: {str(exc)}",
                    event_data={"error": str(exc)},
                ),
            )

    finally:
        db.close()