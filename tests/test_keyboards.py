from app.bot import keyboards
from app.bot.main import build
from app.services.assistant import Reply


def callbacks(markup) -> list[str]:
    return [button.callback_data for row in markup.inline_keyboard for button in row]


def test_answer_buttons_for_question():
    reply = Reply(
        message_id=7, content="", mode="question", source_count=3, suggestion=(2, "Атака")
    )
    assert callbacks(keyboards.answer(reply)) == ["src:7", "cmp:7", "lesson:2", "menu+"]


def test_answer_buttons_for_lesson():
    reply = Reply(message_id=8, content="", mode="lesson", source_count=0)
    assert callbacks(keyboards.answer(reply, lesson_topic_id=4)) == ["done:4", "menu+"]


def test_button_colors():
    reply = Reply(message_id=1, content="", mode="lesson", source_count=1)
    styles = {
        b.callback_data: b.style
        for row in keyboards.answer(reply, lesson_topic_id=2).inline_keyboard
        for b in row
    }
    assert styles == {"src:1": "primary", "done:2": "success", "menu+": "danger"}


def test_history_pagination_buttons():
    assert callbacks(keyboards.history([(5, "x")], page=1, pages=1)) == ["ans:5", "menu"]
    assert callbacks(keyboards.history([(5, "x")], page=2, pages=3)) == [
        "ans:5",
        "hist:1",
        "hist:2",
        "hist:3",
        "menu",
    ]


def test_callback_data_fits_telegram_limit():
    reply = Reply(message_id=10**12, content="", mode="question", source_count=1)
    markups = [
        keyboards.answer(reply, lesson_topic_id=10**6),
        keyboards.main_menu("2024"),
        keyboards.dice(),
        keyboards.sources(list(range(10**9, 10**9 + 8))),
    ]
    assert all(len(data.encode()) <= 64 for m in markups for data in callbacks(m))


def test_every_button_has_handler():
    """Каждая кнопка из клавиатур должна подходить хотя бы под один обработчик."""
    application = build()
    patterns = [
        handler.pattern
        for group in application.handlers.values()
        for handler in group
        if getattr(handler, "pattern", None) is not None
    ]
    reply = Reply(message_id=1, content="", mode="question", source_count=1, suggestion=(1, "x"))
    markups = [
        keyboards.main_menu("2024", next_topic=(1, "Тема")),
        keyboards.editions("2024"),
        keyboards.history([(5, "❓ Вопрос")], page=2, pages=3),
        keyboards.answer(reply, lesson_topic_id=1),
        keyboards.sources([1]),
        keyboards.course([(1, "Тема", "completed")]),
        keyboards.topic(1, "completed"),
        keyboards.topic(1, "not_started"),
        keyboards.next_topic(2),
        keyboards.dice(),
        keyboards.profile(),
        keyboards.clear_confirm(),
        keyboards.admin_users([(1, "Имя", False)], page=2, has_next=True),
        keyboards.admin_user(1, blocked=False),
        keyboards.admin_user(1, blocked=True),
    ]
    for markup in markups:
        for data in callbacks(markup):
            assert any(p.match(data) for p in patterns), data
