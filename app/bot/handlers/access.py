"""Проверка доступа. Выполняется перед всеми остальными обработчиками."""

import asyncio

from sqlalchemy import func
from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import Application, ApplicationHandlerStop, ContextTypes, TypeHandler

from app.bot import keyboards, texts
from app.config import settings
from app.database import SessionLocal
from app.services import access, users


def _status(telegram_id: int, first_name: str) -> str:
    """Возвращает new, blocked или ok и отмечает время обращения."""
    with SessionLocal() as db:
        user = users.find(db, telegram_id)
        if user is None and telegram_id == settings.admin_telegram_id:
            access.add_user(db, telegram_id, first_name)
            return "ok"
        if user is None:
            return "new"
        if user.is_blocked:
            return "blocked"
        user.last_seen_at = func.now()
        db.commit()
        return "ok"


def _register(telegram_id: int, first_name: str, code: str) -> bool:
    with SessionLocal() as db:
        return access.register(db, telegram_id, first_name, code)


async def _deny(update: Update, text: str) -> None:
    if update.callback_query is not None:
        await update.callback_query.answer(text, show_alert=True)
    else:
        await update.effective_chat.send_message(text)


async def check_access(update: Update, _context: ContextTypes.DEFAULT_TYPE) -> None:
    """Пропускает дальше только зарегистрированных. Остальным предлагает ввести код."""
    tg_user, chat = update.effective_user, update.effective_chat
    if tg_user is None or chat is None or chat.type != chat.PRIVATE:
        raise ApplicationHandlerStop

    status = await asyncio.to_thread(_status, tg_user.id, tg_user.first_name)
    if status == "ok":
        return
    if status == "blocked":
        await _deny(update, texts.BLOCKED)
        raise ApplicationHandlerStop

    # Код приходит сообщением или по ссылке t.me/бот?start=КОД, тогда это «/start КОД».
    message = update.message.text if update.message else None
    code = (message or "").removeprefix("/start").strip()
    if not code or code.startswith("/"):
        await _deny(update, texts.REGISTER)
    elif await asyncio.to_thread(_register, tg_user.id, tg_user.first_name, code):
        await chat.send_message(
            texts.REGISTERED, parse_mode=ParseMode.HTML, reply_markup=keyboards.back_to_menu()
        )
    else:
        await _deny(update, texts.CODE_REJECTED)
    raise ApplicationHandlerStop


def register(application: Application) -> None:
    # Группа -1 выполняется раньше остальных, ApplicationHandlerStop не пускает дальше.
    application.add_handler(TypeHandler(Update, check_access), group=-1)
