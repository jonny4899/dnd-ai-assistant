"""Курс новичка: список тем, карточка темы, мини-уроки и отметка о прохождении."""

import asyncio
import html
import logging
from dataclasses import dataclass

from telegram import InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.error import BadRequest
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes, filters

from app.bot import keyboards, texts
from app.bot.common import answer_query, callback_arg, show_screen
from app.bot.handlers.questions import run_assistant
from app.database import SessionLocal
from app.models import Topic
from app.services import assistant, progress, users

log = logging.getLogger(__name__)


@dataclass
class TopicInfo:
    id: int
    number: int
    title: str
    description: str
    status: str


def _course(telegram_id: int, first_name: str) -> list[TopicInfo]:
    with SessionLocal() as db:
        user = users.get_or_create(db, telegram_id, first_name)
        items = progress.get_progress(db, user)
        db.commit()
        return [
            TopicInfo(p.topic.id, p.topic.position, p.topic.title, p.topic.description, p.status)
            for p in items
        ]


def _set_status(telegram_id: int, first_name: str, topic_id: int, status: str) -> None:
    with SessionLocal() as db:
        user = users.get_or_create(db, telegram_id, first_name)
        topic = db.get(Topic, topic_id)
        if topic is not None:
            progress.set_status(db, user, topic, status)
        db.commit()


def _lesson_topic(
    telegram_id: int, first_name: str, topic_id: int | None
) -> tuple[int, str] | None:
    """Тема урока: выбранная или следующая непройденная. Возвращает (id, название)."""
    with SessionLocal() as db:
        user = users.get_or_create(db, telegram_id, first_name)
        topic = db.get(Topic, topic_id) if topic_id else progress.next_topic(db, user)
        db.commit()
        return (topic.id, topic.title) if topic else None


def _give_lesson(telegram_id: int, first_name: str, topic_id: int) -> assistant.Reply:
    with SessionLocal() as db:
        user = users.get_or_create(db, telegram_id, first_name)
        return assistant.give_lesson(db, user, db.get(Topic, topic_id))


def _find(topics: list[TopicInfo], topic_id: int) -> TopicInfo | None:
    return next((topic for topic in topics if topic.id == topic_id), None)


async def show_course(update: Update, _context: ContextTypes.DEFAULT_TYPE) -> None:
    await answer_query(update)
    tg_user = update.effective_user
    topics = await asyncio.to_thread(_course, tg_user.id, tg_user.first_name)
    done = sum(1 for topic in topics if topic.status == "completed")
    lines = [
        texts.COURSE_TOPIC_LINE.format(
            icon=progress.STATUS_ICONS[topic.status],
            number=topic.number,
            title=html.escape(topic.title),
        )
        for topic in topics
    ]
    text = texts.COURSE.format(
        bar=progress.progress_bar(done, len(topics)),
        done=done,
        total=len(topics),
        topics="\n".join(lines),
    )
    markup = keyboards.course([(topic.id, topic.title, topic.status) for topic in topics])
    await show_screen(update, text, markup)


async def _render_topic(update: Update, topic_id: int) -> None:
    tg_user = update.effective_user
    topics = await asyncio.to_thread(_course, tg_user.id, tg_user.first_name)
    topic = _find(topics, topic_id)
    if topic is None:
        return
    text = texts.TOPIC.format(
        icon=progress.STATUS_ICONS[topic.status],
        number=topic.number,
        total=len(topics),
        title=html.escape(topic.title),
        description=html.escape(topic.description),
        status=texts.TOPIC_STATUSES[topic.status],
    )
    await show_screen(update, text, keyboards.topic(topic.id, topic.status))


async def show_topic(update: Update, _context: ContextTypes.DEFAULT_TYPE) -> None:
    await answer_query(update)
    await _render_topic(update, int(callback_arg(update)))


async def change_status(update: Update, _context: ContextTypes.DEFAULT_TYPE) -> None:
    """Кнопки карточки темы: «Отметить пройденной» и «Изучить заново»."""
    action = update.callback_query.data.partition(":")[0]
    topic_id = int(callback_arg(update))
    status = "completed" if action == "mark" else "in_progress"
    tg_user = update.effective_user
    await asyncio.to_thread(_set_status, tg_user.id, tg_user.first_name, topic_id, status)
    await answer_query(update, "Тема пройдена ✅" if status == "completed" else None)
    await _render_topic(update, topic_id)


async def start_lesson(update: Update, _context: ContextTypes.DEFAULT_TYPE) -> None:
    """Урок по выбранной теме (кнопка) или по следующей непройденной (/lesson)."""
    await answer_query(update)
    tg_user = update.effective_user
    topic_id = int(callback_arg(update)) if update.callback_query else None
    topic = await asyncio.to_thread(_lesson_topic, tg_user.id, tg_user.first_name, topic_id)
    if topic is None:
        await update.effective_chat.send_message(texts.ALL_TOPICS_DONE)
        return

    topic_id, title = topic
    await run_assistant(
        update,
        texts.PREPARING_LESSON.format(topic=title),
        lambda: _give_lesson(tg_user.id, tg_user.first_name, topic_id),
        lesson_topic_id=topic_id,
    )


async def complete_from_lesson(update: Update, _context: ContextTypes.DEFAULT_TYPE) -> None:
    """Кнопка «Тема пройдена» под уроком."""
    query = update.callback_query
    topic_id = int(callback_arg(update))
    tg_user = update.effective_user
    await asyncio.to_thread(_set_status, tg_user.id, tg_user.first_name, topic_id, "completed")
    await query.answer("Тема пройдена ✅")

    # Убираем нажатую кнопку, остальные кнопки урока остаются.
    markup = query.message.reply_markup if query.message else None
    if markup is not None:
        rows = [
            [button for button in row if button.callback_data != query.data]
            for row in markup.inline_keyboard
        ]
        try:
            await query.edit_message_reply_markup(InlineKeyboardMarkup([r for r in rows if r]))
        except BadRequest as exc:
            log.debug("Кнопка под уроком не убрана: %s", exc)

    topics = await asyncio.to_thread(_course, tg_user.id, tg_user.first_name)
    current = _find(topics, topic_id)
    following = next((t for t in topics if t.status != "completed"), None)
    text = texts.TOPIC_COMPLETED.format(topic=html.escape(current.title if current else ""))
    if following is not None:
        text += "\n\n" + texts.NEXT_TOPIC.format(topic=html.escape(following.title))
    else:
        text += "\n\n" + texts.COURSE_FINISHED
    await update.effective_chat.send_message(
        text,
        parse_mode=ParseMode.HTML,
        reply_markup=keyboards.next_topic(following.id if following else None),
    )


def register(application: Application) -> None:
    private = filters.ChatType.PRIVATE
    application.add_handler(CommandHandler("course", show_course, filters=private))
    application.add_handler(CommandHandler("lesson", start_lesson, filters=private))
    application.add_handler(CallbackQueryHandler(show_course, pattern=r"^course\+?$"))
    application.add_handler(CallbackQueryHandler(show_topic, pattern=r"^topic:\d+$"))
    application.add_handler(CallbackQueryHandler(change_status, pattern=r"^(mark|reset):\d+$"))
    application.add_handler(CallbackQueryHandler(start_lesson, pattern=r"^lesson:\d+$"))
    application.add_handler(CallbackQueryHandler(complete_from_lesson, pattern=r"^done:\d+$"))
