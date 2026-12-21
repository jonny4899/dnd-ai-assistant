from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.models import EDITIONS, ChatSession, User

NAME_LENGTH = 64


def find(db: Session, telegram_id: int) -> User | None:
    return db.scalar(select(User).where(User.telegram_id == telegram_id))


def get(db: Session, telegram_id: int, first_name: str) -> User:
    user = db.scalars(select(User).where(User.telegram_id == telegram_id)).one()
    if user.first_name != first_name[:NAME_LENGTH]:
        user.first_name = first_name[:NAME_LENGTH]
    return user


def current_session(db: Session, user: User) -> ChatSession:
    session = db.scalar(
        select(ChatSession)
        .where(ChatSession.user_id == user.id)
        .order_by(ChatSession.id.desc())
        .limit(1)
    )
    if session is None:
        session = ChatSession(user_id=user.id)
        db.add(session)
        db.flush()
    return session


def start_new_dialog(db: Session, user: User) -> None:
    db.add(ChatSession(user_id=user.id))
    db.commit()


def clear_history(db: Session, user: User) -> int:
    deleted = db.scalar(text("CALL clear_history(:user_id)"), {"user_id": user.id})
    db.commit()
    return deleted


def set_edition(db: Session, user: User, edition: str) -> None:
    if edition not in EDITIONS:
        raise ValueError(f"Неизвестная редакция: {edition}")
    user.edition = edition
    db.commit()
