"""Test database: SQLite by default, or a throwaway Postgres via TEST_DATABASE_URL.

CI sets TEST_DATABASE_URL to a Postgres service container, so every database
test runs on the same engine as production. Never point it at the real
database: each test drops and recreates every table.
"""

import os

import pytest

from findaroom import db


@pytest.fixture
def db_url(tmp_path):
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        return f"sqlite:///{tmp_path}/test.db"
    if url == os.environ.get("DATABASE_URL"):
        pytest.exit("TEST_DATABASE_URL must not be the production DATABASE_URL")
    if url.startswith(("postgres://", "postgresql://")):
        url = "postgresql+psycopg://" + url.split("://", 1)[1]
    engine = db.get_engine(url)
    db.metadata.drop_all(engine)
    db.metadata.create_all(engine)
    engine.dispose()
    return url


@pytest.fixture
def engine(db_url):
    e = db.get_engine(db_url)
    yield e
    e.dispose()
