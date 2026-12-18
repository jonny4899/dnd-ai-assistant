"""Учебный прогресс пользователя по темам курса."""

from sqlalchemy import select, text
from sqlalchemy.orm import Session, joinedload

from app.models import LearningProgress, Topic, User

STATUS_ICONS = {"completed": "✅", "in_progress": "📖", "not_started": "▫️"}

# Фраза темы подходит, если в вопросе есть все её слова (с учётом словоформ).
# Побеждает тема с наибольшим числом совпавших слов, при равенстве более ранняя.
DETECT_TOPIC = text(
    """
    SELECT k.topic_id
    FROM topic_keywords k
    JOIN topics t ON t.id = k.topic_id
    WHERE to_tsvector('russian', :question) @@ plainto_tsquery('russian', k.phrase)
    GROUP BY k.topic_id, t.position
    ORDER BY SUM(array_length(string_to_array(k.phrase, ' '), 1)) DESC, t.position
    LIMIT 1
    """
)


def progress_bar(done: int, total: int) -> str:
    """Полоса прогресса из квадратов, по одному на тему: 🟩🟩⬜⬜⬜."""
    return "🟩" * done + "⬜" * (total - done)


def get_progress(db: Session, user: User) -> list[LearningProgress]:
    """Прогресс по всем темам в порядке курса. Недостающие записи создаются."""
    topics = db.scalars(select(Topic).order_by(Topic.position)).all()
    existing = {
        p.topic_id: p
        for p in db.scalars(
            select(LearningProgress)
            .options(joinedload(LearningProgress.topic))
            .where(LearningProgress.user_id == user.id)
        )
    }
    result = []
    for topic in topics:
        progress = existing.get(topic.id)
        if progress is None:
            progress = LearningProgress(user_id=user.id, topic=topic, status="not_started")
            db.add(progress)
        result.append(progress)
    db.flush()
    return result


def set_status(db: Session, user: User, topic: Topic, status: str) -> None:
    for progress in get_progress(db, user):
        if progress.topic_id == topic.id:
            progress.status = status
            return


def touch(db: Session, user: User, topic: Topic) -> None:
    """Отмечает, что ученик занимается темой. Пройденная тема остаётся пройденной."""
    for progress in get_progress(db, user):
        if progress.topic_id == topic.id and progress.status == "not_started":
            progress.status = "in_progress"


def next_topic(db: Session, user: User) -> Topic | None:
    for progress in get_progress(db, user):
        if progress.status != "completed":
            return progress.topic
    return None


def detect_topic(db: Session, question: str) -> Topic | None:
    """Тема курса, к которой относится вопрос, по ключевым фразам тем."""
    topic_id = db.scalar(DETECT_TOPIC, {"question": question})
    return db.get(Topic, topic_id) if topic_id else None
