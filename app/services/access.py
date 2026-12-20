"""Доступ к боту: регистрация по коду приглашения, дневной лимит, список учеников."""

import hashlib
import secrets
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.config import settings
from app.models import User

USERS_PAGE_SIZE = 8

CREATE_CODE = text(
    """
    INSERT INTO invite_codes (code_hash, uses_left, expires_at)
    VALUES (:code_hash, :uses, now() + make_interval(days => :days))
    """
)

# Проверка и списание идут одним запросом, поэтому два человека не смогут
# одновременно занять последнее место.
USE_CODE = text(
    """
    UPDATE invite_codes
    SET uses_left = uses_left - 1
    WHERE code_hash = :code_hash AND uses_left > 0 AND expires_at > now()
    RETURNING id
    """
)

ADD_USER = text(
    """
    INSERT INTO users (telegram_id, first_name, invite_code_id)
    VALUES (:telegram_id, :first_name, :invite_code_id)
    """
)

# Первый вопрос за день создаёт строку, следующие увеличивают счётчик.
# Когда лимит исчерпан, условие WHERE не выполняется и запрос ничего не возвращает.
COUNT_QUESTION = text(
    """
    INSERT INTO daily_usage (user_id, questions)
    VALUES (:user_id, 1)
    ON CONFLICT (user_id, day) DO UPDATE
    SET questions = daily_usage.questions + 1
    WHERE daily_usage.questions < :limit
    RETURNING questions
    """
)

ACTIVITY = text(
    """
    SELECT COUNT(*) AS total,
           COUNT(*) FILTER (WHERE last_seen_at > now() - interval '1 day') AS day,
           COUNT(*) FILTER (WHERE last_seen_at > now() - interval '7 days') AS week,
           COUNT(*) FILTER (WHERE last_seen_at > now() - interval '30 days') AS month,
           COUNT(*) FILTER (WHERE is_blocked) AS blocked,
           (SELECT COALESCE(SUM(questions), 0) FROM daily_usage
             WHERE day = CURRENT_DATE) AS questions_today
    FROM users
    """
)

USER_CARD = text(
    """
    SELECT u.id, u.telegram_id, u.first_name, u.created_at, u.last_seen_at, u.is_blocked,
           COALESCE(SUM(d.questions), 0) AS questions,
           COALESCE(SUM(d.questions) FILTER (WHERE d.day = CURRENT_DATE), 0) AS questions_today
    FROM users u
    LEFT JOIN daily_usage d ON d.user_id = u.id
    WHERE u.id = :user_id
    GROUP BY u.id
    """
)


class LimitError(Exception):
    """Дневной лимит вопросов исчерпан."""


@dataclass
class Activity:
    total: int
    day: int
    week: int
    month: int
    blocked: int
    questions_today: int


@dataclass
class UserCard:
    id: int
    telegram_id: int
    first_name: str
    created_at: datetime
    last_seen_at: datetime
    is_blocked: bool
    questions: int
    questions_today: int


def _hash(code: str) -> str:
    return hashlib.sha256(code.strip().upper().encode()).hexdigest()


def create_code(db: Session, uses: int, days: int) -> str:
    """Создаёт код приглашения. Показать его можно только сейчас: в базу идёт хеш."""
    code = secrets.token_hex(8).upper()
    db.execute(CREATE_CODE, {"code_hash": _hash(code), "uses": uses, "days": days})
    db.commit()
    return code


def register(db: Session, telegram_id: int, first_name: str, code: str) -> bool:
    """Регистрирует ученика, если код действует. Списание и запись идут одной транзакцией."""
    code_id = db.scalar(USE_CODE, {"code_hash": _hash(code)})
    if code_id is None:
        return False
    add_user(db, telegram_id, first_name, code_id)
    return True


def add_user(db: Session, telegram_id: int, first_name: str, code_id: int | None = None) -> None:
    db.execute(
        ADD_USER,
        {"telegram_id": telegram_id, "first_name": first_name[:64], "invite_code_id": code_id},
    )
    db.commit()


def count_question(db: Session, user: User) -> None:
    """Засчитывает вопрос. Запись в базу попадёт вместе с ответом, общим commit."""
    params = {"user_id": user.id, "limit": settings.daily_question_limit}
    if db.scalar(COUNT_QUESTION, params) is None:
        raise LimitError


def activity(db: Session) -> Activity:
    return Activity(**db.execute(ACTIVITY).mappings().one())


def users_page(db: Session, page: int) -> tuple[list[User], bool]:
    """Ученики по дате последнего обращения и признак, что есть следующая страница."""
    found = db.scalars(
        select(User)
        .order_by(User.last_seen_at.desc(), User.id)
        .limit(USERS_PAGE_SIZE + 1)
        .offset((page - 1) * USERS_PAGE_SIZE)
    ).all()
    return list(found[:USERS_PAGE_SIZE]), len(found) > USERS_PAGE_SIZE


def user_card(db: Session, user_id: int) -> UserCard | None:
    row = db.execute(USER_CARD, {"user_id": user_id}).mappings().one_or_none()
    return UserCard(**row) if row else None


def set_blocked(db: Session, user_id: int, blocked: bool) -> None:
    user = db.get(User, user_id)
    # Себя администратор заблокировать не может, иначе потеряет доступ к этому экрану.
    if user is not None and user.telegram_id != settings.admin_telegram_id:
        user.is_blocked = blocked
        db.commit()
