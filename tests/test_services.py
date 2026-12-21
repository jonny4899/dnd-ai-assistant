import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import ProgrammingError

from app.database import OwnerSession
from app.models import ChatSession, Message, MessageSource, Topic, User
from app.services import access, answers, assistant, dice, llm, progress, stats, users
from app.services.indexer import SourceEntry
from app.services.search import search_documents


def make_user(db, telegram_id: int, name: str = "Фродо") -> User:
    if users.find(db, telegram_id) is None:
        access.add_user(db, telegram_id, name)
    user = users.get(db, telegram_id, name)
    db.commit()
    return user


def test_user_is_created_once_and_name_is_updated(db):
    make_user(db, 1001)
    make_user(db, 1001, "Сэм")
    found = db.scalars(select(User).where(User.telegram_id == 1001)).all()
    assert [u.first_name for u in found] == ["Сэм"]
    assert found[0].edition == "2024"


def test_unknown_edition_is_rejected(db):
    user = make_user(db, 1002)
    with pytest.raises(ValueError):
        users.set_edition(db, user, "1999")


def test_answer_is_saved_with_sources(db, fake_llm):
    user = make_user(db, 1003)
    reply = assistant.ask(db, user, "Что такое преимущество?", "question")

    assert reply.content == "Бросьте **к20** [1]."
    assert reply.source_count == 1
    refs = answers.sources(db, 1003, reply.message_id)
    assert [(r.source.title, r.pages_label, r.section) for r in refs] == [
        ("Книга игрока", "стр. 12", "Правила › Преимущество")
    ]


def test_wrong_reference_is_removed_from_answer(db, monkeypatch, fake_llm):
    user = make_user(db, 1021)
    monkeypatch.setattr(llm, "complete", lambda messages: "Бросьте к20 [1] дважды [7].")
    reply = assistant.ask(db, user, "Как работает преимущество?", "question")
    assert reply.content == "Бросьте к20 [1] дважды."


def test_page_image_takes_pdf_page_with_offset(db, monkeypatch):
    rendered = []
    monkeypatch.setattr(answers, "render_page", lambda path, page, target: rendered.append(page))
    entry = SourceEntry("test.pdf", "Книга игрока", "2024", page_offset=1)
    monkeypatch.setattr(answers, "read_manifest", lambda docs_dir: [entry])
    document_id = db.scalar(text("SELECT id FROM documents WHERE page_start = 12"))

    _, document = answers.page_image(db, document_id)

    assert document.page_start == 12
    assert rendered == [13]


def test_sources_of_another_user_are_hidden(db, fake_llm):
    user = make_user(db, 1004)
    reply = assistant.ask(db, user, "Что такое преимущество?", "question")
    assert answers.sources(db, 9999, reply.message_id) == []
    assert answers.question_for_answer(db, 9999, reply.message_id) is None


def test_question_for_answer_returns_previous_question(db, fake_llm):
    user = make_user(db, 1005)
    assistant.ask(db, user, "Что такое преимущество?", "question")
    second = assistant.ask(db, user, "А помеха?", "question")
    assert answers.question_for_answer(db, 1005, second.message_id) == "А помеха?"


def test_history_is_reset_by_new_dialog(db, fake_llm):
    user = make_user(db, 1006)
    assistant.ask(db, user, "Что такое преимущество?", "question")
    assistant.ask(db, user, "А помеха?", "question")
    assert len(fake_llm[-1]) == 4

    users.start_new_dialog(db, user)
    assistant.ask(db, user, "Что такое преимущество?", "question")
    assert len(fake_llm[-1]) == 2


def test_edition_filters_rules(db, fake_llm):
    user = make_user(db, 1007)
    users.set_edition(db, user, "2014")
    with pytest.raises(assistant.NothingFoundError):
        assistant.ask(db, user, "Что такое преимущество?", "question")
    assert fake_llm == []


def test_compare_searches_both_editions(db, fake_llm):
    user = make_user(db, 1008)
    reply = assistant.ask(db, user, "Что такое преимущество?", "compare")
    assert reply.mode == "compare"
    assert "2014 | 2024" in fake_llm[-1][0]["content"]


def test_model_error_saves_nothing(db, monkeypatch):
    def broken(_messages):
        raise llm.LLMError("нет связи")

    monkeypatch.setattr(llm, "choose", lambda messages, options: "dnd")
    monkeypatch.setattr(llm, "complete", broken)
    user = make_user(db, 1009)
    with pytest.raises(llm.LLMError):
        assistant.ask(db, user, "Что такое преимущество?", "question")
    db.rollback()
    assert (
        db.scalar(select(Message.id).join(ChatSession).where(ChatSession.user_id == user.id))
        is None
    )


def test_lesson_moves_topic_to_in_progress(db, fake_llm):
    user = make_user(db, 1010)
    topic = progress.next_topic(db, user)
    reply = assistant.give_lesson(db, user, topic)
    assert reply.mode == "lesson"
    statuses = {p.topic_id: p.status for p in progress.get_progress(db, user)}
    assert statuses[topic.id] == "in_progress"


def test_lesson_is_suggested_every_fifth_question(db, fake_llm):
    user = make_user(db, 1011)
    replies = [assistant.ask(db, user, f"Преимущество {i}", "question") for i in range(5)]
    assert [r.suggestion is not None for r in replies] == [False, False, False, False, True]
    assert replies[-1].suggestion[1] == "Создание персонажа"


def test_clear_history_cascades_to_messages(db, fake_llm):
    user = make_user(db, 1012)
    reply = assistant.ask(db, user, "Что такое преимущество?", "question")
    assert users.clear_history(db, user) == 1
    # Массовый DELETE не убирает объекты из кэша сессии, поэтому читаем заново из базы.
    db.expire_all()
    assert db.get(Message, reply.message_id) is None
    assert (
        db.scalar(select(MessageSource).where(MessageSource.message_id == reply.message_id)) is None
    )


def test_profile_stats_from_view(db, fake_llm):
    user = make_user(db, 1013)
    assistant.ask(db, user, "Что такое преимущество?", "question")
    assistant.ask(db, user, "Что такое преимущество?", "compare")
    topic = db.scalar(select(Topic).order_by(Topic.position))
    progress.set_status(db, user, topic, "completed")
    dice.save(db, user, dice.Roll("к20", [20], 0, 20, d20_face=20))
    dice.save(db, user, dice.Roll("2к6", [3, 4], 0, 7))

    p = stats.user_profile(db, user.id)
    assert (p["questions"], p["comparisons"], p["lessons"]) == (1, 1, 0)
    assert p["dialogs"] == 1
    assert (p["topics_completed"], p["topics_total"]) == (1, 5)
    assert (p["dice_rolls"], p["natural_20"], p["natural_1"]) == (2, 1, 0)
    assert p["by_edition"] == {"2024": 2}


def test_history_pages_and_saved_answer(db, fake_llm):
    user = make_user(db, 1014)
    replies = [assistant.ask(db, user, f"Преимущество {i}", "question") for i in range(7)]

    rows, total = answers.history(db, 1014, 1)
    assert total == 7
    assert [row.question for row in rows] == [f"Преимущество {i}" for i in range(6, 1, -1)]
    rows, _ = answers.history(db, 1014, 2)
    assert [row.question for row in rows] == ["Преимущество 1", "Преимущество 0"]

    saved = answers.saved_answer(db, 1014, replies[0].message_id)
    assert saved.content == "Бросьте **к20** [1]."
    assert (saved.mode, saved.source_count) == ("question", 1)
    assert answers.saved_answer(db, 9999, replies[0].message_id) is None
    assert answers.history(db, 9999, 1) == ([], 0)


def test_search_finds_other_word_forms(db):
    found = search_documents(db, "Как бросать с преимуществом?", "2024", 8)
    assert [d.section for d in found] == ["Правила › Преимущество"]


def test_search_drops_weak_fragments():
    with OwnerSession() as owner:
        add = text(
            "INSERT INTO documents (source_id, chunk_index, section, page_start, page_end, "
            "content_chunk, token_count) VALUES (1, 0, :section, 1, 1, :body, 1)"
        )
        owner.execute(add, {"section": "Сражение › Укрытие", "body": "Укрытие даёт бонус к КД."})
        owner.execute(
            add, {"section": "Еда", "body": "Пища и вода. " * 30 + "Можно спрятаться в укрытии."}
        )
        found = [d.section for d in search_documents(owner, "Как работает укрытие?", "2024", 8)]
        owner.rollback()
    assert found == ["Сражение › Укрытие"]


def test_topic_is_detected_by_keywords(db):
    assert progress.detect_topic(db, "Как бросать спасбросок от смерти?").title == "Урон и хиты"
    assert progress.detect_topic(db, "Сколько длится короткий отдых?").title == "Отдых"
    assert progress.detect_topic(db, "Привет!") is None


@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM documents",
        "UPDATE topics SET title = ''",
        "DELETE FROM messages",
        "DROP TABLE users",
        "UPDATE users SET telegram_id = 1",
        "UPDATE invite_codes SET expires_at = now()",
        "INSERT INTO invite_codes (code_hash, uses_left, expires_at) VALUES ('x', 1, now())",
        "CREATE TABLE notes (id integer)",
    ],
)
def test_bot_role_cannot_change_books_or_schema(db, sql):
    with pytest.raises(ProgrammingError, match="InsufficientPrivilege"):
        db.execute(text(sql))
    db.rollback()


def test_trigger_updates_time_when_status_changes(db):
    user = make_user(db, 1020)
    topic = db.scalar(select(Topic).order_by(Topic.position))
    progress.set_status(db, user, topic, "in_progress")
    db.commit()
    query = text(
        "SELECT last_interaction_at FROM learning_progress WHERE user_id = :u AND topic_id = :t"
    )
    before = db.scalar(query, {"u": user.id, "t": topic.id})

    progress.set_status(db, user, topic, "completed")
    db.commit()

    assert db.scalar(query, {"u": user.id, "t": topic.id}) > before
