"""Declarative base and naming conventions for SQLAlchemy tables.

Migrations are hand-written against ``SPEC/11_DATA_MODEL.sql``. The table definitions here
mirror the columns the application reads or writes; they are not used to create the schema.
"""

from __future__ import annotations

from sqlalchemy import MetaData
from sqlalchemy.orm import DeclarativeBase

NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_name)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """Declarative base shared by every persistence model."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)
