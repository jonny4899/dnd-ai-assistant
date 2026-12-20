"""Экран администратора: активность, список учеников и блокировка."""

import asyncio
import html

from telegram import Update
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes, filters

from app.bot import keyboards, texts
from app.bot.common import answer_query, callback_arg, show_screen
from app.config import settings
from app.database import SessionLocal
from app.services import access

DATE_FORMAT = "%d.%m.%Y %H:%M"


def _is_admin(update: Update) -> bool:
    return update.effective_user.id == settings.admin_telegram_id


def _overview(page: int) -> tuple[access.Activity, list[tuple[int, str, bool]], bool]:
    with SessionLocal() as db:
        found, has_next = access.users_page(db, page)
        items = [(user.id, user.first_name, user.is_blocked) for user in found]
        return access.activity(db), items, has_next


def _card(user_id: int) -> access.UserCard | None:
    with SessionLocal() as db:
        return access.user_card(db, user_id)


def _set_blocked(user_id: int, blocked: bool) -> None:
    with SessionLocal() as db:
        access.set_blocked(db, user_id, blocked)


async def show_users(update: Update, _context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_admin(update):
        return
    await answer_query(update)
    page = int(callback_arg(update)) if update.callback_query else 1
    activity, items, has_next = await asyncio.to_thread(_overview, page)
    text = texts.ADMIN.format(
        total=activity.total,
        day=activity.day,
        week=activity.week,
        month=activity.month,
        blocked=activity.blocked,
        questions=activity.questions_today,
    )
    await show_screen(update, text, keyboards.admin_users(items, page, has_next))


async def _render_card(update: Update, user_id: int) -> None:
    card = await asyncio.to_thread(_card, user_id)
    if card is None:
        return
    text = texts.ADMIN_USER.format(
        name=html.escape(card.first_name),
        telegram_id=card.telegram_id,
        created=card.created_at.astimezone().strftime(DATE_FORMAT),
        seen=card.last_seen_at.astimezone().strftime(DATE_FORMAT),
        today=card.questions_today,
        limit=settings.daily_question_limit,
        questions=card.questions,
        status=texts.USER_BLOCKED if card.is_blocked else texts.USER_ACTIVE,
    )
    await show_screen(update, text, keyboards.admin_user(card.id, card.is_blocked))


async def show_user(update: Update, _context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_admin(update):
        return
    await answer_query(update)
    await _render_card(update, int(callback_arg(update)))


async def change_block(update: Update, _context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_admin(update):
        return
    await answer_query(update)
    user_id = int(callback_arg(update))
    blocked = update.callback_query.data.startswith("block:")
    await asyncio.to_thread(_set_blocked, user_id, blocked)
    await _render_card(update, user_id)


def register(application: Application) -> None:
    private = filters.ChatType.PRIVATE
    application.add_handler(CommandHandler("admin", show_users, filters=private))
    application.add_handler(CallbackQueryHandler(show_users, pattern=r"^users:\d+$"))
    application.add_handler(CallbackQueryHandler(show_user, pattern=r"^user:\d+$"))
    application.add_handler(CallbackQueryHandler(change_block, pattern=r"^(block|unblock):\d+$"))
