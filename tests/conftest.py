import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from api.main import create_app
from api.settings import Settings


@pytest.fixture
def app(monkeypatch):
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL is required for PostgreSQL integration tests")

    from uuid import uuid4

    from alembic import command
    from alembic.config import Config

    root_url = make_url(url)
    temp_name = f"agentic_test_{uuid4().hex}"
    admin = create_engine(root_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f'CREATE DATABASE "{temp_name}"'))
    database_url = root_url.set(database=temp_name).render_as_string(hide_password=False)
    monkeypatch.setenv("DATABASE_URL", database_url)
    app = create_app(
        Settings(database_url=database_url, secure_cookies=False, llm_provider="offline")
    )
    try:
        command.upgrade(Config("alembic.ini"), "head")
        yield app
    finally:
        app.state.mcp.close()
        with admin.connect() as connection:
            connection.execute(text(f'DROP DATABASE "{temp_name}" WITH (FORCE)'))
        admin.dispose()


@pytest.fixture
def client(app):
    with TestClient(app, headers={"X-Agentic-Request": "1"}) as test_client:
        yield test_client
