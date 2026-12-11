"""Shared declarative base for all application models."""

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Models inherit this class to register tables in shared metadata."""

