from collections import Counter

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, select

from app.config import settings
from app.models import Project, Task
from app.schemas import utc_today


def test_first_migration_adds_demo_data_once(tmp_path, monkeypatch):
    database_url = f"sqlite:///{tmp_path / 'demo.sqlite3'}"
    monkeypatch.setattr(settings, "database_url", database_url)
    config = Config("alembic.ini")
    command.upgrade(config, "head")
    command.upgrade(config, "head")

    engine = create_engine(database_url)
    try:
        with engine.connect() as connection:
            projects = connection.execute(select(Project.id, Project.name)).all()
            tasks = connection.execute(
                select(Task.project_id, Task.status, Task.priority, Task.due_date)
            ).all()
        assert {"Курсовая работа", "Подготовка к защите"} <= {project.name for project in projects}
        assert len(projects) == 20
        assert len(tasks) == 1000
        assert Counter(task.project_id for task in tasks) == {
            project.id: 50 for project in projects
        }
        assert {task.status for task in tasks} == {"todo", "in_progress", "done"}
        assert {task.priority for task in tasks} == {"low", "medium", "high"}
        assert any(
            task.status != "done" and task.due_date < utc_today() for task in tasks if task.due_date
        )
    finally:
        engine.dispose()
