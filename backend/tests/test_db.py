"""Exercise session infrastructure against PostgreSQL in isolated test schemas."""

import os
from uuid import uuid4

import pytest
from sqlalchemy import ForeignKey, String, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, mapped_column, sessionmaker
from sqlalchemy.schema import CreateSchema, DropSchema

from app.db import Base
from app.db.connection import create_db_engine, database_url
from app.db import session as db_session


class DbTestParent(Base):
    __tablename__ = "db_test_parents"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)


class DbTestChild(Base):
    __tablename__ = "db_test_children"

    id: Mapped[int] = mapped_column(primary_key=True)
    parent_id: Mapped[int] = mapped_column(ForeignKey("db_test_parents.id"))


@pytest.fixture
def database(monkeypatch):
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to run PostgreSQL integration tests.")
    engine = create_db_engine(url)
    schema = f"test_db_{uuid4().hex}"
    try:
        with engine.begin() as connection:
            connection.execute(CreateSchema(schema))
        engine = engine.execution_options(schema_translate_map={None: schema})
        try:
            Base.metadata.create_all(engine)
            factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
            monkeypatch.setattr(db_session, "SessionLocal", factory)
            yield engine, factory, url
        finally:
            with engine.begin() as connection:
                connection.execute(DropSchema(schema, cascade=True))
    finally:
        engine.dispose()


def test_database_mode_switch(monkeypatch):
    url = "postgresql://example.org/production"
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("PGHOST", "localhost")
    monkeypatch.delenv("APP_ENV", raising=False)
    assert database_url() == url
    monkeypatch.setenv("APP_ENV", "local")
    assert database_url().host == "localhost"
    monkeypatch.setenv("APP_ENV", "production")
    assert database_url() == url
    monkeypatch.delenv("DATABASE_URL")
    with pytest.raises(ValueError, match="DATABASE_URL"):
        database_url()
    monkeypatch.setenv("APP_ENV", "typo")
    with pytest.raises(ValueError, match="APP_ENV"):
        database_url()


def test_engine_uses_psycopg_for_plain_postgresql_url():
    engine = create_db_engine("postgresql://postgres@localhost/tickets")
    try:
        assert engine.dialect.name == "postgresql"
        assert engine.dialect.driver == "psycopg"
    finally:
        engine.dispose()


@pytest.mark.parametrize("url", ["sqlite:///:memory:", "sqlite:///tickets.db"])
def test_engine_rejects_sqlite(url):
    with pytest.raises(ValueError, match="Only PostgreSQL"):
        create_db_engine(url)


def test_committed_data_survives_a_new_engine(database):
    engine, factory, url = database
    with factory.begin() as session:
        session.add(DbTestParent(name="persisted"))

    other_engine = create_db_engine(url).execution_options(
        **engine.get_execution_options()
    )
    try:
        with other_engine.connect() as connection:
            assert connection.scalar(select(DbTestParent.name)) == "persisted"
    finally:
        other_engine.dispose()


def test_dependency_creates_independent_sessions_and_releases_connections(database):
    engine, _, _ = database
    first = db_session.get_db()
    second = db_session.get_db()
    first_session, second_session = next(first), next(second)
    assert first_session is not second_session
    first_session.execute(select(1))
    second_session.execute(select(1))
    first.close()
    second.close()
    assert engine.pool.checkedout() == 0


def test_dependency_does_not_commit_unfinished_work(database):
    _, factory, _ = database
    dependency = db_session.get_db()
    session = next(dependency)
    session.add(DbTestParent(name="unfinished"))
    session.flush()
    with pytest.raises(StopIteration):
        next(dependency)
    with factory() as verification:
        assert verification.scalar(select(func.count()).select_from(DbTestParent)) == 0


def test_dependency_keeps_explicitly_committed_work(database):
    _, factory, _ = database
    dependency = db_session.get_db()
    session = next(dependency)
    session.add(DbTestParent(name="committed"))
    session.commit()
    with pytest.raises(StopIteration):
        next(dependency)
    with factory() as verification:
        assert verification.scalar(select(DbTestParent.name)) == "committed"


def test_dependency_rolls_back_and_releases_connection_on_error(database):
    engine, factory, _ = database
    dependency = db_session.get_db()
    session = next(dependency)
    session.add(DbTestParent(name="duplicate"))
    session.flush()
    session.add(DbTestParent(name="duplicate"))
    with pytest.raises(IntegrityError) as failure:
        session.flush()
    with pytest.raises(IntegrityError):
        dependency.throw(failure.value)
    assert engine.pool.checkedout() == 0
    with factory() as verification:
        assert verification.scalar(select(func.count()).select_from(DbTestParent)) == 0


def test_postgresql_enforces_foreign_keys(database):
    _, factory, _ = database
    with factory() as session:
        session.add(DbTestChild(parent_id=999))
        with pytest.raises(IntegrityError):
            session.commit()
