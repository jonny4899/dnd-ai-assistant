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


def user_profile(db: Session, user_id: int) -> dict:
    profile = dict(db.execute(USER_STATS, {"user_id": user_id}).mappings().one())
    profile["topics_total"] = db.scalar(TOPICS_TOTAL)
    profile["by_edition"] = dict(db.execute(QUESTIONS_BY_EDITION, {"user_id": user_id}).all())
    return profile
