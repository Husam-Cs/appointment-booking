"""Integration fixtures: real Postgres, tables created fresh per test."""
import pytest

from app.db import SessionLocal, engine
from app.models.models import Base


@pytest.fixture()
def db_session():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(engine)
