
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.project import Project
from app.schemas.project import ProjectCreate


def create_project(db: Session, data: ProjectCreate):
    project = Project(
        name=data.name,
        description=data.description,
        repository_url=data.repository_url,
        default_branch=data.default_branch
    )

    db.add(project)
    db.commit()
    db.refresh(project)

    return project


def get_projects(db: Session):
    return db.query(Project).all()


def get_project(db: Session, project_id: int):
    project = db.query(Project).filter(
        Project.id == project_id
    ).first()

    if not project:
        raise HTTPException(
            status_code=404,
            detail="Project not found"
        )

    return project


def delete_project(db: Session, project_id: int):
    project = get_project(db, project_id)

    db.delete(project)
    db.commit()

    return {"message": "Project deleted successfully"}
