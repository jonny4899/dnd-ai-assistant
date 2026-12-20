"""Главное меню, справка, выбор редакции и новый диалог."""

import asyncio
import html
from dataclasses import dataclass

from telegram import Update
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes, filters

from app.bot import keyboards, texts
from app.bot.common import answer_query, callback_arg, show_screen
from app.config import settings
from app.database import SessionLocal
from app.services import progress, users


@dataclass
class MenuData:
    edition: str
    done: int
    total: int
    # Следующая непройденная тема (id, название) для кнопки «Продолжить курс».
    next_topic: tuple[int, str] | None


def _menu_data(telegram_id: int, first_name: str) -> MenuData:
    with SessionLocal() as db:
        user = users.get(db, telegram_id, first_name)
        items = progress.get_progress(db, user)
        db.commit()
        left = [item.topic for item in items if item.status != "completed"]
        return MenuData(
            edition=user.edition,
            done=len(items) - len(left),
            total=len(items),
            next_topic=(left[0].id, left[0].title) if left else None,
        )


def _set_edition(telegram_id: int, first_name: str, edition: str) -> None:
    with SessionLocal() as db:
        users.set_edition(db, users.get(db, telegram_id, first_name), edition)


def _new_dialog(telegram_id: int, first_name: str) -> None:
    with SessionLocal() as db:
        users.start_new_dialog(db, users.get(db, telegram_id, first_name))


async def show_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await answer_query(update)
    await _render_menu(update, context)


async def _render_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    context.user_data.pop("compare_next", None)
    tg_user = update.effective_user
    data = await asyncio.to_thread(_menu_data, tg_user.id, tg_user.first_name)
    text = texts.MAIN_MENU.format(
        name=html.escape(tg_user.first_name),
        edition=data.edition,
        bar=progress.progress_bar(data.done, data.total),
        done=data.done,
        total=data.total,
    )
    await show_screen(update, text, keyboards.main_menu(data.edition, data.next_topic))


async def show_help(update: Update, _context: ContextTypes.DEFAULT_TYPE) -> None:
    await answer_query(update)
    await show_screen(
        update,
        texts.HELP.format(limit=settings.daily_question_limit),
        keyboards.back_to_menu(),
    )


async def show_editions(update: Update, _context: ContextTypes.DEFAULT_TYPE) -> None:
    await answer_query(update)
    tg_user = update.effective_user
    edition = (await asyncio.to_thread(_menu_data, tg_user.id, tg_user.first_name)).edition
    await show_screen(update, texts.EDITION.format(edition=edition), keyboards.editions(edition))


async def choose_edition(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    edition = callback_arg(update)
    tg_user = update.effective_user
    await asyncio.to_thread(_set_edition, tg_user.id, tg_user.first_name, edition)
    await update.callback_query.answer(texts.EDITION_CHANGED.format(edition=edition))
    # После выбора возвращаемся в меню, где видна новая редакция.
    await _render_menu(update, context)


async def new_dialog(update: Update, _context: ContextTypes.DEFAULT_TYPE) -> None:
    tg_user = update.effective_user
    await asyncio.to_thread(_new_dialog, tg_user.id, tg_user.first_name)
    if update.callback_query is not None:
        await update.callback_query.answer(texts.NEW_DIALOG, show_alert=True)
    else:
        await update.message.reply_text(texts.NEW_DIALOG)


def register(application: Application) -> None:
    private = filters.ChatType.PRIVATE
    application.add_handler(CommandHandler(["start", "menu"], show_menu, filters=private))
    application.add_handler(CommandHandler("help", show_help, filters=private))
    application.add_handler(CommandHandler("edition", show_editions, filters=private))
    application.add_handler(CommandHandler("new", new_dialog, filters=private))
    application.add_handler(CallbackQueryHandler(show_menu, pattern=r"^menu\+?$"))
    application.add_handler(CallbackQueryHandler(show_help, pattern=r"^help$"))
    application.add_handler(CallbackQueryHandler(show_editions, pattern=r"^edition$"))
    application.add_handler(CallbackQueryHandler(choose_edition, pattern=r"^ed:(2014|2024)$"))
    application.add_handler(CallbackQueryHandler(new_dialog, pattern=r"^new$"))
