"""Статистика ученика для экрана «Профиль».

Запросы написаны на SQL: основные показатели берутся из представления
v_user_stats (миграция 0001), разбивка вопросов по редакциям считается
отдельным запросом с GROUP BY.
"""

from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import text
from sqlalchemy.orm import Session

USER_STATS = text("SELECT * FROM v_user_stats WHERE user_id = :user_id")

TOPICS_TOTAL = text("SELECT COUNT(*) FROM topics")

QUESTIONS_BY_EDITION = text(
    """
    SELECT m.edition, COUNT(*) AS total
    FROM messages m
    JOIN chat_sessions s ON s.id = m.session_id
    WHERE s.user_id = :user_id
      AND m.role = 'user'
      AND m.edition IS NOT NULL
    GROUP BY m.edition
    ORDER BY m.edition
    """
)


@dataclass
class Profile:
    registered_at: datetime
    dialogs: int
    questions: int
    comparisons: int
    lessons: int
    topics_completed: int
    topics_total: int
    dice_rolls: int
    natural_20: int
    natural_1: int
    by_edition: dict[str, int] = field(default_factory=dict)


def user_profile(db: Session, user_id: int) -> Profile:
    row = db.execute(USER_STATS, {"user_id": user_id}).mappings().one()
    by_edition = {
        edition: total for edition, total in db.execute(QUESTIONS_BY_EDITION, {"user_id": user_id})
    }
    return Profile(
        registered_at=row["registered_at"].astimezone(),
        dialogs=row["dialogs"],
        questions=row["questions"],
        comparisons=row["comparisons"],
        lessons=row["lessons"],
        topics_completed=row["topics_completed"],
        topics_total=db.scalar(TOPICS_TOTAL),
        dice_rolls=row["dice_rolls"],
        natural_20=row["natural_20"],
        natural_1=row["natural_1"],
        by_edition=by_edition,
    )
