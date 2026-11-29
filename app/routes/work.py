from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Query, Response
from sqlalchemy import Select, and_, func, not_, select
from sqlalchemy.exc import IntegrityError

from app.db import Db
from app.models import Priority, Project, Status, Task
from app.schemas import (
    ProjectCreate,
    ProjectPatch,
    ProjectRead,
    ProjectStats,
    TaskCreate,
    TaskPatch,
    TaskRead,
    utc_today,
)

projects = APIRouter(prefix="/projects", tags=["projects"])
tasks = APIRouter(prefix="/tasks", tags=["tasks"])
Id = Annotated[int, Path(gt=0, le=2147483647)]
Offset = Annotated[int, Query(ge=0, le=2147483647)]
Limit = Annotated[int, Query(ge=1, le=100)]


def get_project(db: Db, project_id: int) -> Project:
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(404, "Project not found")
    return project


def overdue_condition():
    return and_(Task.due_date.is_not(None), Task.due_date < utc_today(), Task.status != Status.DONE)


def task_selection() -> Select:
    return select(Task, overdue_condition().label("overdue"))


def get_task(db: Db, task_id: int) -> Task:
    task = db.get(Task, task_id)
    if task is None:
        raise HTTPException(404, "Task not found")
    return task


def task_response(task: Task, overdue: bool) -> TaskRead:
    fields = {name: getattr(task, name) for name in TaskRead.model_fields if name != "overdue"}
    return TaskRead(**fields, overdue=overdue)


def save_task(db: Db, task: Task) -> TaskRead:
    try:
        db.flush()
        response = task_response(*db.execute(task_selection().where(Task.id == task.id)).one())
        db.commit()
        return response
    except IntegrityError as exc:
        db.rollback()
        if getattr(exc.orig, "sqlstate", None) == "23503":
            raise HTTPException(409, "Project changed during task update") from exc
        raise


@projects.post("", response_model=ProjectRead, status_code=201, summary="Create project")
def create_project(body: ProjectCreate, db: Db):
    project = Project(**body.model_dump())
    db.add(project)
    db.commit()
    db.refresh(project)
    return project


@projects.get("", response_model=list[ProjectRead], summary="List projects")
def list_projects(db: Db, offset: Offset = 0, limit: Limit = 50):
    return db.scalars(select(Project).order_by(Project.id).offset(offset).limit(limit)).all()


@projects.get("/{project_id}", response_model=ProjectRead, summary="Get project")
def read_project(project_id: Id, db: Db):
    return get_project(db, project_id)


@projects.patch("/{project_id}", response_model=ProjectRead, summary="Update project")
def patch_project(project_id: Id, body: ProjectPatch, db: Db):
    project = get_project(db, project_id)
    for key, value in body.model_dump(exclude_unset=True).items():
        setattr(project, key, value)
    db.commit()
    db.refresh(project)
    return project


@projects.delete("/{project_id}", status_code=204, summary="Delete project and its tasks")
def delete_project(project_id: Id, db: Db):
    db.delete(get_project(db, project_id))
    db.commit()
    return Response(status_code=204)


@projects.get("/{project_id}/stats", response_model=ProjectStats, summary="Get project progress")
def project_stats(project_id: Id, db: Db):
    overdue = overdue_condition()
    stats = db.execute(
        select(
            Project.id,
            func.count(Task.id).label("total"),
            func.count(Task.id).filter(Task.status == Status.TODO).label("todo"),
            func.count(Task.id).filter(Task.status == Status.IN_PROGRESS).label("in_progress"),
            func.count(Task.id).filter(Task.status == Status.DONE).label("done"),
            func.count(Task.id).filter(overdue).label("overdue"),
        )
        .outerjoin(Task, Task.project_id == Project.id)
        .where(Project.id == project_id)
        .group_by(Project.id)
    ).one_or_none()
    if stats is None:
        raise HTTPException(404, "Project not found")
    return ProjectStats(
        project_id=project_id,
        total=stats.total,
        todo=stats.todo,
        in_progress=stats.in_progress,
        done=stats.done,
        overdue=stats.overdue,
        completion_percent=round(stats.done / stats.total * 100, 2) if stats.total else 0,
    )


@tasks.post("", response_model=TaskRead, status_code=201, summary="Create task")
def create_task(body: TaskCreate, db: Db):
    get_project(db, body.project_id)
    task = Task(**body.model_dump())
    db.add(task)
    return save_task(db, task)


@tasks.get("", response_model=list[TaskRead], summary="List and filter tasks")
def list_tasks(
    db: Db,
    status: Status | None = None,
    priority: Priority | None = None,
    project_id: Annotated[int | None, Query(gt=0, le=2147483647)] = None,
    overdue: bool | None = None,
    offset: Offset = 0,
    limit: Limit = 50,
):
    query = task_selection()
    if status is not None:
        query = query.where(Task.status == status)
    if priority is not None:
        query = query.where(Task.priority == priority)
    if project_id is not None:
        query = query.where(Task.project_id == project_id)
    if overdue is not None:
        condition = overdue_condition()
        query = query.where(condition if overdue else not_(condition))
    rows = db.execute(query.order_by(Task.id).offset(offset).limit(limit))
    return [task_response(*row) for row in rows]


@tasks.get("/{task_id}", response_model=TaskRead, summary="Get task")
def read_task(task_id: Id, db: Db):
    row = db.execute(task_selection().where(Task.id == task_id)).one_or_none()
    if row is None:
        raise HTTPException(404, "Task not found")
    return task_response(*row)


@tasks.patch("/{task_id}", response_model=TaskRead, summary="Update task")
def patch_task(task_id: Id, body: TaskPatch, db: Db):
    task = get_task(db, task_id)
    changes = body.model_dump(exclude_unset=True)
    if "project_id" in changes:
        get_project(db, changes["project_id"])
    for key, value in changes.items():
        setattr(task, key, value)
    return save_task(db, task)


@tasks.delete("/{task_id}", status_code=204, summary="Delete task")
def delete_task(task_id: Id, db: Db):
    db.delete(get_task(db, task_id))
    db.commit()
    return Response(status_code=204)
