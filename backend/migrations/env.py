"""Alembic entry point. Migrations are plain SQL and use the app's engine."""

from alembic import context

from app.db import engine

with engine.connect() as connection:
    context.configure(connection=connection)
    with context.begin_transaction():
        context.run_migrations()
