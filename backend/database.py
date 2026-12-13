import os

import psycopg
from dotenv import load_dotenv
from psycopg.rows import dict_row

load_dotenv()

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id          SERIAL PRIMARY KEY,
    google_sub  TEXT UNIQUE NOT NULL,   -- Google's permanent user id (never changes)
    email       TEXT NOT NULL,
    name        TEXT,
    picture     TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
"""


def get_conn():
    """Open a connection. Rows come back as dicts. Use with `with`: commits on success."""
    return psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row)


def init_db():
    """Create tables if they don't exist. Runs on app startup."""
    with get_conn() as conn:
        conn.execute(SCHEMA)


def try_conn():
    db_url = os.environ.get("DATABASE_URL")
    if not db_url:
        return "db: invalid database url"

    try:
        with psycopg.connect(db_url) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1;")
                return "db: successful connection"

    except Exception as error:
        return f"db: failed to connect: {error}"
