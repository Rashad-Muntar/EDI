import importlib
from logging.config import fileConfig
import pkgutil

from alembic import context
from sqlalchemy import engine_from_config, pool

from edi.core.config import settings
from edi.infrastructure.database.base import Base
from edi.modules.ingestion.infrastructure.persistence.models import (
    DocumentModel,
    DocumentChunkModel,
)
import edi.modules

config = context.config



if config.config_file_name is not None:
    fileConfig(config.config_file_name)

for _, module_name, is_pkg in pkgutil.iter_modules(edi.modules.__path__):
    if is_pkg:
        importlib.import_module(f"edi.modules.{module_name}.module")


# Alembic uses this metadata to detect model changes.
target_metadata = Base.metadata


def get_database_url() -> str:
    return settings.DATABASE_URL


def run_migrations_offline() -> None:
    url = get_database_url()

    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    configuration = config.get_section(
        config.config_ini_section,
        {},
    )

    configuration["sqlalchemy.url"] = get_database_url()

    connectable = engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()


