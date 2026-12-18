"""Пользователи бота и их диалоги."""

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.models import EDITIONS, ChatSession, User

NAME_LENGTH = 64


def get_or_create(db: Session, telegram_id: int, first_name: str) -> User:
    """Находит пользователя по Telegram ID, при первом обращении создаёт запись."""
    first_name = first_name[:NAME_LENGTH]
    user = db.scalar(select(User).where(User.telegram_id == telegram_id))
    if user is None:
        user = User(telegram_id=telegram_id, first_name=first_name)
        db.add(user)
        db.flush()
    elif user.first_name != first_name:
        # Имя в Telegram можно поменять, поэтому оно обновляется при каждом обращении.
        user.first_name = first_name
    return user


def current_session(db: Session, user: User) -> ChatSession:
    """Текущий диалог: последний начатый. Если диалогов ещё нет, создаётся новый."""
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
    """Начинает новый диалог. Модель не будет видеть прошлые вопросы."""
    db.add(ChatSession(user_id=user.id))
    db.commit()


def clear_history(db: Session, user: User) -> int:
    """Удаляет все диалоги пользователя процедурой clear_history и возвращает их количество."""
    deleted = db.scalar(text("CALL clear_history(:user_id)"), {"user_id": user.id})
    db.commit()
    return deleted


def set_edition(db: Session, user: User, edition: str) -> None:
    if edition not in EDITIONS:
        raise ValueError(f"Неизвестная редакция: {edition}")
    user.edition = edition
    db.commit()
