"""Тесты работают с отдельной базой dnd_test и не обращаются к сети."""

import os
from pathlib import Path

from dotenv import load_dotenv

# Роли те же, что у бота, а база отдельная, чтобы тесты не трогали рабочие данные.
load_dotenv(Path(__file__).resolve().parent.parent / ".env")
for name in ("DATABASE_URL", "OWNER_DATABASE_URL"):
    os.environ[name] = os.environ[name].rsplit("/", 1)[0] + "/dnd_test"
os.environ["TELEGRAM_BOT_TOKEN"] = "123456:TEST-TOKEN"
os.environ["ADMIN_TELEGRAM_ID"] = "7001"
os.environ["DAILY_QUESTION_LIMIT"] = "30"

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.config import BASE_DIR  # noqa: E402
from app.database import OwnerSession, SessionLocal, owner_engine  # noqa: E402
from app.models import Document, Source  # noqa: E402
from app.services import llm  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def database():
    # Каждый запуск начинается с пустой схемы.
    with owner_engine.begin() as connection:
        connection.execute(text("DROP SCHEMA public CASCADE"))
        connection.execute(text("CREATE SCHEMA public"))
    command.upgrade(Config(str(BASE_DIR / "alembic.ini")), "head")
    _add_rules_fragment()
    yield


def _add_rules_fragment() -> None:
    """Один фрагмент Книги игрока 2024, чтобы поиску было что находить."""
    with OwnerSession() as db:
        source = Source(
            filename="test.pdf", source_path="docs/test.pdf", title="Книга игрока", edition="2024"
        )
        db.add(source)
        db.flush()
        db.add(
            Document(
                source_id=source.id,
                chunk_index=0,
                section="Правила › Преимущество",
                page_start=12,
                page_end=12,
                content_chunk="Преимущество: бросьте два к20 и возьмите больший результат.",
                token_count=20,
            )
        )
        db.commit()


@pytest.fixture
def fake_llm(monkeypatch):
    """Подменяет модель: возвращает готовый ответ и запоминает, что ей отправили."""
    calls = []

    def complete(messages):
        calls.append(messages)
        return "Бросьте **к20** [1]."

    monkeypatch.setattr(llm, "complete", complete)
    monkeypatch.setattr(llm, "choose", lambda messages, options: "dnd")
    return calls


@pytest.fixture
def db():
    """Сессия под ролью бота, с теми же правами, что в работе."""
    with SessionLocal() as session:
        yield session
