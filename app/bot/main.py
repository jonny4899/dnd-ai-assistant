"""Сборка и запуск Telegram-бота."""

import asyncio
import logging

from telegram import BotCommand, Update
from telegram.ext import Application, ContextTypes
from telegram.request import BaseRequest

from app.bot import texts
from app.bot.handlers import access, admin, course, dice, history, menu, profile, questions
from app.config import settings
from app.services import llm

log = logging.getLogger(__name__)

COMMANDS = [
    BotCommand("menu", "Главное меню"),
    BotCommand("course", "Курс новичка"),
    BotCommand("lesson", "Урок по следующей теме"),
    BotCommand("compare", "Сравнить редакции 2014 и 2024"),
    BotCommand("roll", "Бросить кубики"),
    BotCommand("history", "Прошлые вопросы и ответы"),
    BotCommand("profile", "Профиль и статистика"),
    BotCommand("edition", "Выбрать редакцию правил"),
    BotCommand("new", "Начать новый диалог"),
    BotCommand("help", "Как пользоваться ботом"),
]


async def _warm_up_model() -> None:
    try:
        await asyncio.to_thread(llm.warm_up)
    except llm.LLMError as exc:
        log.warning("Модель пока недоступна: %s", exc)
    else:
        log.info("Модель %s загружена в память", settings.ollama_model)


async def _on_startup(application: Application) -> None:
    # Профиль бота в Telegram задаётся здесь, а не вручную через @BotFather,
    # чтобы описание и команды всегда совпадали с кодом.
    await application.bot.set_my_commands(COMMANDS)
    await application.bot.set_my_description(texts.BOT_DESCRIPTION)
    await application.bot.set_my_short_description(texts.BOT_SHORT_DESCRIPTION)
    bot = await application.bot.get_me()
    log.info("Бот @%s запущен, модель %s", bot.username, settings.ollama_model)
    # Загрузка модели занимает до минуты, поэтому идёт в фоне, пока бот уже работает.
    # Ссылка на задачу хранится в bot_data, иначе сборщик мусора может её удалить.
    application.bot_data["warm_up"] = asyncio.create_task(_warm_up_model())


async def _on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    log.error("Ошибка при обработке обновления", exc_info=context.error)
    if isinstance(update, Update) and update.effective_chat is not None:
        try:
            await update.effective_chat.send_message(texts.UNKNOWN_ERROR)
        except Exception:  # сообщение об ошибке не должно ронять бота
            log.exception("Не удалось сообщить пользователю об ошибке")


def build(request: BaseRequest | None = None) -> Application:
    """Собирает приложение. request позволяет подменить HTTP-клиент в тестах."""
    builder = (
        Application.builder()
        .token(settings.telegram_bot_token)
        .concurrent_updates(True)
        .post_init(_on_startup)
    )
    if request is not None:
        builder = builder.request(request).get_updates_request(request)
    application = builder.build()
    for module in (access, admin, menu, course, dice, history, profile, questions):
        module.register(application)
    application.add_error_handler(_on_error)
    return application


def run() -> None:
    """Запускает бота и опрашивает Telegram, пока его не остановят (Ctrl+C)."""
    if not settings.telegram_bot_token:
        raise SystemExit("Не задан TELEGRAM_BOT_TOKEN в файле .env")
    logging.basicConfig(
        format="%(asctime)s %(levelname)s %(name)s: %(message)s", level=logging.INFO
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)
    build().run_polling(allowed_updates=[Update.MESSAGE, Update.CALLBACK_QUERY])
