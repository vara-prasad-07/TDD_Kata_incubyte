"""Baseline schema setup used by the existing installation instructions."""
from app.db import Base


def upgrade(engine, schema):
    Base.metadata.create_all(engine.execution_options(schema_translate_map={None:schema}))
