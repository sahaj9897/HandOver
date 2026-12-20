from fastapi import APIRouter, BackgroundTasks, Depends
from sqlalchemy.orm import Session

from app.api.access import can_access, current_connection
from app.db.database import get_db
from app.schemas.task import TaskCreate, TaskResponse
from app.schemas.agent_run import AgentRunCreate
from app.services import task_service
from app.services.agent_run_service import create_agent_run
from app.services.agent_runner import run_agent_task


router = APIRouter(prefix="/tasks", tags=["Tasks"])


@router.post("/", response_model=TaskResponse)
def create_task(
    data: TaskCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    connection=Depends(current_connection),
):
    # Create the task record.
    task = task_service.create_task(db, data)

    # Store the task and selected branch as the agent run input.
    run = create_agent_run(
        db,
        AgentRunCreate(
            task_id=task.id,
            agent_name="LangGraph",
            input_data={
                "task": task.description or task.title,
                "repository_branch": data.repository_branch,
                # The owner. Only this GitHub user can see and approve it.
                "github_user_id": (
                    connection.github_user_id if connection else None
                ),
                "_connection_id": connection.id if connection else None,
            },
        ),
    )

    # Execute the agent workflow after returning the API response.
    background_tasks.add_task(
        run_agent_task,
        task.id,
        run.id,
    )

    return task


@router.get("/", response_model=list[TaskResponse])
def get_tasks(
    db: Session = Depends(get_db),
    connection=Depends(current_connection),
):
    return [
        task for task in task_service.get_tasks(db)
        if all(can_access(run, connection) for run in task.agent_runs)
    ]


@router.get("/project/{project_id}", response_model=list[TaskResponse])
def get_project_tasks(
    project_id: int,
    db: Session = Depends(get_db),
):
    return task_service.get_project_tasks(db, project_id)


@router.get("/{task_id}", response_model=TaskResponse)
def get_task(
    task_id: int,
    db: Session = Depends(get_db),
):
    return task_service.get_task(db, task_id)


@router.patch("/{task_id}/status", response_model=TaskResponse)
def update_task_status(
    task_id: int,
    status: str,
    db: Session = Depends(get_db),
):
    return task_service.update_task_status(db, task_id, status)


@router.delete("/{task_id}")
def delete_task(
    task_id: int,
    db: Session = Depends(get_db),
):
    return task_service.delete_task(db, task_id)