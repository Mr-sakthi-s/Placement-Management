from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from app.database.base import Base
from app.core.config import settings
from app import models  # noqa: F401 - register model metadata

config = context.config
config.set_main_option("sqlalchemy.url", settings.database_url)
if config.config_file_name:
    fileConfig(config.config_file_name)
target_metadata = Base.metadata


def include_object(object_, name, type_, reflected, compare_to):
    # PostgreSQL canonicalizes trim() in expression indexes as TRIM(BOTH FROM ...),
    # while the equivalent SQLAlchemy text expression remains lower(trim(...)).
    # The index is explicitly created in migration 20261209_03; skip only this
    # textual-equivalence comparison so alembic check does not propose a rebuild.
    if type_ == "index" and name in {
        "uq_students_register_number_normalized", "uq_users_email_normalized"
    }:
        return False
    return True


def run_migrations_offline() -> None:
    context.configure(url=settings.database_url, target_metadata=target_metadata,
                      literal_binds=True, dialect_opts={"paramstyle": "named"})
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(config.get_section(config.config_ini_section) or {},
                                     prefix="sqlalchemy.", poolclass=pool.NullPool)
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata,
                          include_object=include_object)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
