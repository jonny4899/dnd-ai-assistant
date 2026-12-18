"""Профиль ученика со статистикой и удаление истории диалогов."""

import asyncio
import html

from telegram import Update
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes, filters

from app.bot import keyboards, texts
from app.bot.common import answer_query, show_screen
from app.database import SessionLocal
from app.services import stats, users


def _profile(telegram_id: int, first_name: str) -> tuple[str, stats.Profile]:
    with SessionLocal() as db:
        user = users.get_or_create(db, telegram_id, first_name)
        db.commit()
        return user.edition, stats.user_profile(db, user.id)


def _clear(telegram_id: int, first_name: str) -> int:
    with SessionLocal() as db:
        return users.clear_history(db, users.get_or_create(db, telegram_id, first_name))


def _profile_text(name: str, edition: str, profile: stats.Profile) -> str:
    crits = by_edition = ""
    if profile.natural_20 or profile.natural_1:
        crits = texts.PROFILE_CRITS.format(
            natural_20=profile.natural_20, natural_1=profile.natural_1
        )
    if profile.by_edition:
        editions = ", ".join(f"{ed}: {count}" for ed, count in profile.by_edition.items())
        by_edition = texts.PROFILE_BY_EDITION.format(editions=editions)
    return texts.PROFILE.format(
        name=html.escape(name),
        date=profile.registered_at.strftime("%d.%m.%Y"),
        edition=edition,
        dialogs=profile.dialogs,
        questions=profile.questions,
        comparisons=profile.comparisons,
        lessons=profile.lessons,
        topics_completed=profile.topics_completed,
        topics_total=profile.topics_total,
        dice_rolls=profile.dice_rolls,
        crits=crits,
        by_edition=by_edition,
    )


async def _render_profile(update: Update) -> None:
    tg_user = update.effective_user
    edition, profile = await asyncio.to_thread(_profile, tg_user.id, tg_user.first_name)
    text = _profile_text(tg_user.first_name, edition, profile)
    await show_screen(update, text, keyboards.profile())


async def show_profile(update: Update, _context: ContextTypes.DEFAULT_TYPE) -> None:
    await answer_query(update)
    await _render_profile(update)


async def ask_clear(update: Update, _context: ContextTypes.DEFAULT_TYPE) -> None:
    await answer_query(update)
    await show_screen(update, texts.CLEAR_CONFIRM, keyboards.clear_confirm())


async def clear(update: Update, _context: ContextTypes.DEFAULT_TYPE) -> None:
    tg_user = update.effective_user
    count = await asyncio.to_thread(_clear, tg_user.id, tg_user.first_name)
    await answer_query(update, texts.HISTORY_CLEARED.format(count=count))
    await _render_profile(update)


def register(application: Application) -> None:
    private = filters.ChatType.PRIVATE
    application.add_handler(CommandHandler("profile", show_profile, filters=private))
    application.add_handler(CallbackQueryHandler(show_profile, pattern=r"^profile$"))
    application.add_handler(CallbackQueryHandler(ask_clear, pattern=r"^clear$"))
    application.add_handler(CallbackQueryHandler(clear, pattern=r"^clear_yes$"))
