"""Регистрация, блокировка, дневной лимит и отказ отвечать не по теме."""

import asyncio
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import text
from telegram import Update

from app.bot.handlers import questions
from app.bot.main import build
from app.database import OwnerSession, SessionLocal
from app.services import access, assistant, llm, topic_check, users
from tests.test_handlers import FakeTelegram, button, command, text_message

ADMIN_ID = 7001


@pytest.fixture
def bot():
    """Отправляет обновление от имени указанного пользователя."""
    fake = FakeTelegram()
    application = build(fake)
    asyncio.run(application.initialize())

    def send(telegram_id: int, raw: dict) -> FakeTelegram:
        sender = {"id": telegram_id, "is_bot": False, "first_name": f"Ученик {telegram_id}"}
        raw.get("message", raw.get("callback_query"))["from"] = sender
        asyncio.run(application.process_update(Update.de_json(raw, application.bot)))
        return fake

    yield send
    asyncio.run(application.shutdown())


def new_code(uses: int = 5, days: int = 1) -> str:
    with OwnerSession() as db:
        return access.create_code(db, uses, days)


def registered(telegram_id: int) -> bool:
    with SessionLocal() as db:
        return users.find(db, telegram_id) is not None


def test_stranger_cannot_use_bot(bot, fake_llm):
    fake = bot(6001, command("/start"))
    assert "код приглашения" in fake.texts("sendMessage")[-1]
    bot(6001, text_message("Что такое преимущество?"))
    bot(6001, button("course"))
    assert fake_llm == []
    assert fake.texts("editMessageText") == []
    assert not registered(6001)


def test_registration_by_message_and_by_link(bot):
    code = new_code()
    fake = bot(6002, text_message(code.lower()))
    assert "Вы зарегистрированы" in fake.texts("sendMessage")[-1]
    bot(6003, command(f"/start {code}"))
    assert registered(6002) and registered(6003)
    fake = bot(6002, command("/menu"))
    assert "Наставник" in fake.texts("sendMessage")[-1]


def test_code_is_stored_as_hash():
    code = new_code()
    with OwnerSession() as db:
        stored = db.scalars(text("SELECT code_hash FROM invite_codes")).all()
    assert code not in stored
    assert all(len(value) == 64 for value in stored)


def test_expired_code_is_rejected(bot):
    fake = bot(6004, text_message(new_code(days=0)))
    assert "Код не подошёл" in fake.texts("sendMessage")[-1]
    assert not registered(6004)


def test_last_place_goes_to_one_of_two_students():
    code = new_code(uses=1)

    def join(telegram_id: int) -> bool:
        with SessionLocal() as db:
            return access.register(db, telegram_id, "Ученик", code)

    with ThreadPoolExecutor() as pool:
        assert sorted(pool.map(join, (6005, 6006))) == [False, True]


def test_admin_blocks_and_unblocks_student(bot, fake_llm):
    with SessionLocal() as db:
        access.add_user(db, 6007, "Боромир")
        user_id = users.find(db, 6007).id

    fake = bot(ADMIN_ID, command("/admin"))
    assert "Ученики" in fake.texts("sendMessage")[-1]
    fake = bot(ADMIN_ID, button(f"block:{user_id}"))
    assert "Доступ: <b>закрыт</b>" in fake.texts("editMessageText")[-1]

    fake = bot(6007, text_message("Что такое преимущество?"))
    assert "закрыл вам доступ" in fake.texts("sendMessage")[-1]
    assert fake_llm == []

    bot(ADMIN_ID, button(f"unblock:{user_id}"))
    bot(6007, text_message("Что такое преимущество?"))
    assert len(fake_llm) == 1


def test_student_cannot_use_admin_commands(bot):
    with SessionLocal() as db:
        access.add_user(db, 6008, "Голлум")
        user_id = users.find(db, 6008).id
    fake = bot(6008, command("/admin"))
    bot(6008, button(f"block:{user_id}"))
    assert fake.texts("sendMessage") == [] and fake.texts("editMessageText") == []


def test_daily_limit_survives_history_cleanup(fake_llm):
    with SessionLocal() as db:
        access.add_user(db, 6009, "Пиппин")
        user = users.find(db, 6009)
        db.execute(
            text("INSERT INTO daily_usage (user_id, questions) VALUES (:id, 29)"), {"id": user.id}
        )
        assistant.ask(db, user, "Что такое преимущество?", "question")
        users.clear_history(db, user)
        with pytest.raises(access.LimitError):
            assistant.ask(db, user, "Что такое преимущество?", "question")


def test_off_topic_question_is_refused_but_counted(db, fake_llm, monkeypatch):
    monkeypatch.setattr(llm, "choose", lambda messages, options: "other")
    access.add_user(db, 6010, "Мерри")
    user = users.find(db, 6010)
    with pytest.raises(assistant.OffTopicError):
        assistant.ask(db, user, "Какая столица Франции?", "question")
    assert fake_llm == []
    assert access.user_card(db, user.id).questions_today == 1


def test_topic_check_sees_previous_question(monkeypatch):
    sent = []
    monkeypatch.setattr(llm, "choose", lambda messages, options: sent.append(messages) or "dnd")
    assert topic_check.is_about_game("А подробнее?", "Как работает укрытие?")
    assert "Как работает укрытие?" in sent[0][-1]["content"]


def test_second_question_waits_for_first_answer(bot, fake_llm):
    with SessionLocal() as db:
        access.add_user(db, 6011, "Гимли")
    questions._busy.add(6011)
    fake = bot(6011, text_message("Что такое преимущество?"))
    questions._busy.discard(6011)
    assert "ещё отвечаю" in fake.texts("sendMessage")[-1]
    assert fake_llm == []
