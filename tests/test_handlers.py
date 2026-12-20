"""Обработчики бота целиком: от входящего обновления до запроса к Telegram.

Вместо сети используется FakeTelegram: он запоминает вызовы методов Bot API
и возвращает правдоподобные ответы.
"""

import asyncio
import json

import pytest
from telegram import Update
from telegram.request import BaseRequest

from app.bot.main import build
from app.database import SessionLocal
from app.services import access, users

USER_ID = 5001
CHAT = {"id": USER_ID, "type": "private"}
FROM = {"id": USER_ID, "is_bot": False, "first_name": "Арагорн"}


class FakeTelegram(BaseRequest):
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []
        self._message_id = 100

    async def initialize(self) -> None:
        pass

    async def shutdown(self) -> None:
        pass

    @property
    def read_timeout(self) -> float:
        return 1.0

    async def do_request(self, url, method, request_data=None, **_timeouts):
        endpoint = url.rsplit("/", 1)[-1]
        params = request_data.parameters if request_data else {}
        self.calls.append((endpoint, params))

        if endpoint == "getMe":
            result = {"id": 1, "is_bot": True, "first_name": "Бот", "username": "test_bot"}
        elif endpoint.startswith(("send", "edit")) and endpoint != "sendChatAction":
            self._message_id += 1
            result = {
                "message_id": self._message_id,
                "date": 0,
                "chat": CHAT,
                "text": params.get("text", ""),
            }
        else:
            result = True
        return 200, json.dumps({"ok": True, "result": result}).encode()

    def texts(self, endpoint: str) -> list[str]:
        return [p.get("text") or p.get("caption", "") for e, p in self.calls if e == endpoint]

    def buttons(self) -> list[str]:
        """callback_data кнопок из последнего сообщения с клавиатурой."""
        for _endpoint, params in reversed(self.calls):
            markup = params.get("reply_markup")
            if markup:
                return [b["callback_data"] for row in markup["inline_keyboard"] for b in row]
        return []


def command(text: str, update_id: int = 1) -> dict:
    name = text.split()[0]
    return {
        "update_id": update_id,
        "message": {
            "message_id": 1,
            "date": 0,
            "chat": CHAT,
            "from": FROM,
            "text": text,
            "entities": [{"type": "bot_command", "offset": 0, "length": len(name)}],
        },
    }


def text_message(text: str, update_id: int = 1) -> dict:
    return {
        "update_id": update_id,
        "message": {"message_id": 1, "date": 0, "chat": CHAT, "from": FROM, "text": text},
    }


def button(data: str, update_id: int = 1, keyboard: list[str] | None = None) -> dict:
    """Нажатие кнопки data под сообщением с кнопками keyboard."""
    message = {"message_id": 50, "date": 0, "chat": CHAT, "text": "экран"}
    if keyboard:
        message["reply_markup"] = {
            "inline_keyboard": [[{"text": d, "callback_data": d}] for d in keyboard]
        }
    return {
        "update_id": update_id,
        "callback_query": {
            "id": "q1",
            "from": FROM,
            "chat_instance": "c1",
            "data": data,
            "message": message,
        },
    }


@pytest.fixture
def bot():
    with SessionLocal() as db:
        if users.find(db, USER_ID) is None:
            access.add_user(db, USER_ID, "Арагорн")
    fake = FakeTelegram()
    application = build(fake)
    asyncio.run(application.initialize())

    def send(raw: dict) -> FakeTelegram:
        update = Update.de_json(raw, application.bot)
        asyncio.run(application.process_update(update))
        return fake

    yield send
    asyncio.run(application.shutdown())


def test_start_shows_main_menu(bot):
    fake = bot(command("/start"))
    assert "D&amp;D Наставник" in fake.texts("sendMessage")[-1]
    assert "Арагорн" in fake.texts("sendMessage")[-1]
    assert "course" in fake.buttons()


def test_menu_button_edits_screen(bot):
    fake = bot(button("course"))
    assert fake.calls[-1][0] == "editMessageText"
    assert "Курс новичка" in fake.texts("editMessageText")[-1]
    assert fake.buttons()[-1] == "menu"


def test_question_gets_answer_with_buttons(bot, fake_llm):
    fake = bot(text_message("Что такое преимущество?"))
    assert fake.texts("sendMessage")[-1].startswith("🔎 Ищу ответ")
    answer = fake.texts("editMessageText")[-1]
    assert answer == "Бросьте <b>к20</b> [1]."
    kinds = [data.split(":")[0] for data in fake.buttons()]
    assert kinds == ["src", "cmp", "menu+"]


def test_sources_button_lists_fragments(bot, fake_llm):
    fake = bot(text_message("Что такое преимущество?"))
    source_button = next(b for b in fake.buttons() if b.startswith("src:"))
    fake = bot(button(source_button))
    assert "Источники ответа" in fake.texts("sendMessage")[-1]
    assert "стр. 12" in fake.texts("sendMessage")[-1]


def test_compare_mode_waits_for_question(bot, fake_llm):
    bot(button("compare"))
    fake = bot(text_message("Как работает отдых?"))
    assert fake.texts("sendMessage")[-1].startswith("🔎 Сравниваю")


def test_model_error_is_shown(bot, monkeypatch):
    from app.services import llm

    def broken_choose(_messages, _options):
        raise llm.LLMError("Ollama не отвечает")

    monkeypatch.setattr(llm, "choose", broken_choose)
    fake = bot(text_message("Что такое преимущество?"))
    shown = fake.texts("editMessageText")[-1]
    assert "Модель сейчас недоступна" in shown
    assert "Ollama" not in shown


def test_dice_roll_and_profile(bot):
    fake = bot(button("roll:20"))
    assert "Итог:" in fake.texts("editMessageText")[-1]
    fake = bot(command("/roll 2к6+3"))
    assert "2к6+3" in fake.texts("sendMessage")[-1]
    fake = bot(command("/roll к7"))
    assert "Такого кубика нет" in fake.texts("sendMessage")[-1]

    fake = bot(command("/profile"))
    assert "Бросков кубиков: <b>2</b>" in fake.texts("sendMessage")[-1]


def test_lesson_and_completion(bot, fake_llm):
    fake = bot(command("/lesson"))
    assert fake.texts("sendMessage")[-1].startswith("📖 Готовлю урок")
    lesson_buttons = fake.buttons()
    done = next(b for b in lesson_buttons if b.startswith("done:"))
    fake = bot(button(done, keyboard=lesson_buttons))
    assert "пройдена" in fake.texts("sendMessage")[-1]
    # Под уроком осталась только кнопка «Меню», «Тема пройдена» убрана.
    edited = [p for e, p in fake.calls if e == "editMessageReplyMarkup"][-1]
    remaining = [
        b["callback_data"] for row in edited["reply_markup"]["inline_keyboard"] for b in row
    ]
    assert remaining == ["menu+"]

    # Нажатие без клавиатуры (например, её уже убрали) не должно ломать обработчик.
    fake = bot(button(done))
    assert "пройдена" in fake.texts("sendMessage")[-1]


def test_history_reopens_answer(bot, fake_llm):
    bot(text_message("Что такое преимущество?"))
    fake = bot(command("/history"))
    answer_button = next(b for b in fake.buttons() if b.startswith("ans:"))
    fake = bot(button(answer_button))
    reopened = fake.texts("sendMessage")[-1]
    assert reopened.startswith("🕘 <i>Что такое преимущество?</i>")
    assert "Бросьте <b>к20</b>" in reopened
    assert [b.split(":")[0] for b in fake.buttons()] == ["src", "cmp", "menu+"]


def test_menu_offers_to_continue_course(bot):
    fake = bot(command("/menu"))
    assert fake.buttons()[0].startswith("lesson:")


def test_edition_switch(bot):
    fake = bot(button("ed:2014"))
    assert any(e == "answerCallbackQuery" for e, _ in fake.calls)
    assert "Редакция правил: <b>2014</b>" in fake.texts("editMessageText")[-1]
    bot(button("ed:2024"))
