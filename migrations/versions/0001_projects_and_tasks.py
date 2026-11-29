"""Create projects and tasks."""

from datetime import UTC, datetime, timedelta

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    projects = op.create_table(
        "projects",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    tasks = op.create_table(
        "tasks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "project_id",
            sa.Integer(),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("title", sa.String(160), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("priority", sa.String(8), nullable=False),
        sa.Column("due_date", sa.Date()),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("status IN ('todo', 'in_progress', 'done')", name="ck_task_status"),
        sa.CheckConstraint("priority IN ('low', 'medium', 'high')", name="ck_task_priority"),
    )
    op.create_index("ix_tasks_project_id", "tasks", ["project_id"])
    op.create_index("ix_tasks_due_date", "tasks", ["due_date"])
    insert_demo_data(projects, tasks)


def insert_demo_data(projects, tasks):
    today = datetime.now(UTC).date()
    project_names = [
        "Курсовая работа",
        "Подготовка к защите",
        "Обновление сайта",
        "Планирование конференции",
        "Запуск блога",
        "Разработка мобильного приложения",
        "Исследование пользователей",
        "Учебный курс",
        "Подготовка портфолио",
        "Выставка фотографий",
        "Организация хакатона",
        "Электронная библиотека",
        "Редизайн личного кабинета",
        "Документация API",
        "Тестирование сервиса",
        "Анализ обращений пользователей",
        "Автоматизация отчётов",
        "Командный семинар",
        "Подготовка рассылки",
        "Обновление базы знаний",
    ]
    actions = [
        "Собрать требования",
        "Определить объём работы",
        "Уточнить сроки",
        "Подготовить материалы",
        "Выполнить работу",
        "Проверить результат",
        "Собрать обратную связь",
        "Исправить замечания",
        "Согласовать результат",
        "Обновить документацию",
    ]
    priorities = ("low", "medium", "high")
    open_statuses = ("todo", "in_progress")

    for project_number, name in enumerate(project_names):
        op.execute(projects.insert().values(name=name))
        project_id = sa.select(projects.c.id).where(projects.c.name == name).scalar_subquery()
        completed_tasks = (project_number % 9 + 1) * 5
        rows = []
        for task_number in range(50):
            action = actions[task_number % len(actions)]
            stage = task_number // len(actions) + 1
            status = open_statuses[(task_number + project_number) % len(open_statuses)]
            if (task_number * 7) % 50 < completed_tasks:
                status = "done"
            due_date = today + timedelta(days=(task_number + project_number) % 27 - 10)
            rows.append(
                {
                    "project_id": project_id,
                    "title": f"{action} (этап {stage})",
                    "status": status,
                    "priority": priorities[(task_number // 3 + project_number) % len(priorities)],
                    "due_date": due_date if task_number % 7 else None,
                }
            )
        op.execute(tasks.insert().values(rows))


def downgrade():
    op.drop_table("tasks")
    op.drop_table("projects")
