"""Alembic environment. The database URL comes from the application settings."""

from __future__ import annotations

from alembic import context
from sqlalchemy import create_engine

from clipforge_platform.models import Base
from clipforge_platform.settings import get_settings

target_metadata = Base.metadata


def run_migrations() -> None:
    engine = create_engine(get_settings().database_url)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
        with context.begin_transaction():
            context.run_migrations()


run_migrations()
