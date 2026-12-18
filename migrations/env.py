from logging.config import fileConfig

from alembic import context

from app import models  # noqa: F401  регистрирует таблицы в Base.metadata
from app.database import Base, owner_engine

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata

# Схему меняет только владелец, у роли бота на это нет прав.
with owner_engine.connect() as connection:
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()
