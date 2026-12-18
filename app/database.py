"""Подключение к PostgreSQL и фабрики сессий SQLAlchemy."""

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import settings

# Бот работает под ролью dnd_bot: она читает и пишет данные, но не меняет схему
# и не может изменить книги.
engine = create_engine(settings.database_url)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)

# Миграции и индексация книг выполняются от владельца схемы dnd_owner.
owner_engine = create_engine(settings.owner_database_url)
OwnerSession = sessionmaker(bind=owner_engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass
