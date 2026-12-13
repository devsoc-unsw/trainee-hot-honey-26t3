"""
Shared pytest setup.

Tests run against a separate database (<your db name>_test) on the same
Postgres server, so they never touch your dev data. It is created
automatically if it does not exist, and the users table is emptied before
every test.
"""
import os

import psycopg
import pytest
from dotenv import load_dotenv

load_dotenv()

# Point the app at the test database BEFORE the app is imported.
_dev_url = os.environ["DATABASE_URL"]
_base, _dev_db = _dev_url.rsplit("/", 1)
TEST_DB = f"{_dev_db}_test"
os.environ["DATABASE_URL"] = f"{_base}/{TEST_DB}"

# Make sure tests never depend on the real cookie setting.
os.environ["COOKIE_SECURE"] = "false"


def _create_test_db_if_missing():
    with psycopg.connect(f"{_base}/postgres", autocommit=True) as conn:
        exists = conn.execute(
            "SELECT 1 FROM pg_database WHERE datname = %s", (TEST_DB,)
        ).fetchone()
        if not exists:
            conn.execute(f'CREATE DATABASE "{TEST_DB}"')


_create_test_db_if_missing()


@pytest.fixture(autouse=True)
def clean_db():
    from database import get_conn, init_db

    init_db()
    with get_conn() as conn:
        conn.execute("TRUNCATE users RESTART IDENTITY CASCADE")
    yield


@pytest.fixture
def client():
    from fastapi.testclient import TestClient

    from main import app

    # `with` runs the app's startup (lifespan) code, like a real server.
    with TestClient(app) as c:
        yield c
