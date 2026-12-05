"""Alembic: runs the migrations against the app's database (settings.database_url).

Sync on purpose: psycopg 3 takes the same URL both ways, and migrations need no event loop.
"""

from alembic import context
from sqlalchemy import create_engine

import src.core.database.models_registry  # noqa: F401  (every model in Base.metadata)
from src.core.config import get_settings
from src.core.database import Base

url = context.config.get_main_option("sqlalchemy.url") or get_settings().database_url
engine = create_engine(url)
with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()
engine.dispose()
