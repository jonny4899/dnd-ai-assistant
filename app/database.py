from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import settings

engine = create_engine(settings.database_url)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)

owner_engine = create_engine(settings.owner_database_url)
OwnerSession = sessionmaker(bind=owner_engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass
