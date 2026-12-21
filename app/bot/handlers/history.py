import asyncio
import html

from telegram import Update
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes, filters

from app.bot import keyboards, texts
from app.bot.common import answer_query, callback_arg, send_answer, show_screen
from app.bot.formatting import to_telegram_html
from app.database import SessionLocal
from app.services import answers
from app.services.assistant import Reply

LABEL_LENGTH = 40


def _history(telegram_id, page):
    with SessionLocal() as db:
        return answers.history(db, telegram_id, page)


def _saved(telegram_id: int, message_id: int) -> tuple[Reply | None, str | None]:
    with SessionLocal() as db:
        return (
            answers.saved_answer(db, telegram_id, message_id),
            answers.question_for_answer(db, telegram_id, message_id),
        )


def _label(mode: str, question: str | None) -> str:
    question = question or ""
    if len(question) > LABEL_LENGTH:
        question = question[: LABEL_LENGTH - 1].rstrip() + "…"
    return f"{texts.HISTORY_ICONS[mode]} {question}"


async def show_history(update: Update, _context: ContextTypes.DEFAULT_TYPE) -> None:
    await answer_query(update)
    page = int(callback_arg(update)) if update.callback_query else 1
    rows, total = await asyncio.to_thread(_history, update.effective_user.id, page)
    if not rows:
        await show_screen(update, texts.HISTORY_EMPTY, keyboards.back_to_menu())
        return
    pages = (total + answers.HISTORY_PAGE_SIZE - 1) // answers.HISTORY_PAGE_SIZE
    text = texts.HISTORY.format(total=total, page=page, pages=pages)
    labels = [(row.id, _label(row.mode, row.question)) for row in rows]
    await show_screen(update, text, keyboards.history(labels, page, pages))


async def show_answer(update: Update, _context: ContextTypes.DEFAULT_TYPE) -> None:
    await answer_query(update)
    message_id = int(callback_arg(update))
    reply, question = await asyncio.to_thread(_saved, update.effective_user.id, message_id)
    if reply is None:
        await update.effective_chat.send_message(texts.ANSWER_MISSING)
        return
    text = texts.ANSWER_AGAIN.format(question=html.escape(question or "")) + to_telegram_html(
        reply.content
    )
    await send_answer(update, None, text, keyboards.answer(reply))


def register(application: Application) -> None:
    private = filters.ChatType.PRIVATE
    application.add_handler(CommandHandler("history", show_history, filters=private))
    application.add_handler(CallbackQueryHandler(show_history, pattern=r"^hist:\d+$"))
    application.add_handler(CallbackQueryHandler(show_answer, pattern=r"^ans:\d+$"))
