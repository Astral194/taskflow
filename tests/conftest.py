import os

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, event
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.main import app
from app.models import Project, Task


@pytest.fixture(scope="session")
def migrated_db(tmp_path_factory):
    url = os.getenv("TEST_DATABASE_URL")
    if url is None:
        url = f"sqlite:///{tmp_path_factory.mktemp('db') / 'taskflow.sqlite3'}"
    # The explicit TEST_DATABASE_URL must refer to a disposable database.
    original_url = settings.database_url
    settings.database_url = url
    config = Config("alembic.ini")
    engine = create_engine(url)

    if engine.dialect.name == "sqlite":

        @event.listens_for(engine, "connect")
        def activate_foreign_keys(connection, _):
            connection.execute("PRAGMA foreign_keys=ON")

    try:
        command.upgrade(config, "head")
        command.check(config)
        with engine.begin() as connection:
            connection.execute(delete(Task))
            connection.execute(delete(Project))
        yield engine
        command.downgrade(config, "base")
    finally:
        settings.database_url = original_url
        engine.dispose()


@pytest.fixture
def client(migrated_db):
    def test_db():
        with Session(migrated_db) as session:
            yield session

    app.dependency_overrides[get_db] = test_db
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()
        with migrated_db.begin() as connection:
            connection.execute(delete(Task))
            connection.execute(delete(Project))
