from fastapi import FastAPI, HTTPException
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.db import Db
from app.metrics import configure_metrics
from app.routes.holidays import router as holidays
from app.routes.work import projects, tasks

app = FastAPI(
    title="TaskFlow API",
    version="1.0.0",
    description="Projects, tasks, deadlines, progress, and public holidays. Dates use UTC.",
    openapi_tags=[
        {"name": "projects", "description": "Project management and aggregated task statistics."},
        {"name": "tasks", "description": "Task management, filtering, and deadline tracking."},
        {"name": "holidays", "description": "Nager.Date public holidays cached in Redis."},
        {"name": "health", "description": "Process liveness and database readiness."},
    ],
)
app.include_router(projects, prefix="/api/v1")
app.include_router(tasks, prefix="/api/v1")
app.include_router(holidays, prefix="/api/v1")
configure_metrics(app)


@app.get("/health/live", tags=["health"])
def live():
    return {"status": "ok"}


@app.get("/health/ready", tags=["health"])
def ready(db: Db):
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        raise HTTPException(503, "Database unavailable") from exc
    return {"status": "ready"}
