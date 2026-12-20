"""Вопросы к ассистенту, сравнение редакций, источники ответа и страницы книги."""

import asyncio
import html
import logging
from collections.abc import Callable

from telegram import Update
from telegram.constants import ChatAction, ParseMode
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from app.bot import keyboards, texts
from app.bot.common import answer_query, callback_arg, send_answer, show_screen
from app.bot.formatting import to_telegram_html
from app.config import settings
from app.database import SessionLocal
from app.services import answers, assistant, users
from app.services.access import LimitError
from app.services.llm import LLMError

log = logging.getLogger(__name__)

MAX_QUESTION = 2000

# Кому модель отвечает прямо сейчас. Без этого один человек мог бы прислать
# сотню сообщений подряд и занять модель для всех.
_busy: set[int] = set()


def _edition(telegram_id: int, first_name: str) -> str:
    with SessionLocal() as db:
        user = users.get(db, telegram_id, first_name)
        db.commit()
        return user.edition


def _ask(telegram_id: int, first_name: str, question: str, mode: str) -> assistant.Reply:
    with SessionLocal() as db:
        user = users.get(db, telegram_id, first_name)
        return assistant.ask(db, user, question, mode)


def _sources(telegram_id: int, message_id: int) -> list[answers.SourceRef]:
    with SessionLocal() as db:
        return answers.sources(db, telegram_id, message_id)


def _question(telegram_id: int, message_id: int) -> str | None:
    with SessionLocal() as db:
        return answers.question_for_answer(db, telegram_id, message_id)


def _page(document_id: int) -> answers.PageImage | None:
    with SessionLocal() as db:
        return answers.page_image(db, document_id)


async def run_assistant(
    update: Update,
    status_text: str,
    work: Callable[[], assistant.Reply],
    lesson_topic_id: int | None = None,
) -> None:
    """Показывает статус «Ищу ответ…», запускает модель и выводит ответ на месте статуса."""
    chat = update.effective_chat
    user_id = update.effective_user.id
    if user_id in _busy:
        await chat.send_message(texts.WAIT_FOR_ANSWER)
        return

    _busy.add(user_id)
    try:
        status = await chat.send_message(status_text)
        await chat.send_action(ChatAction.TYPING)
        # Модель отвечает несколько секунд, в отдельном потоке она не задерживает
        # сообщения других пользователей.
        reply = await asyncio.to_thread(work)
    except LimitError:
        await status.edit_text(texts.LIMIT_REACHED.format(limit=settings.daily_question_limit))
        return
    except assistant.OffTopicError:
        await status.edit_text(texts.OFF_TOPIC)
        return
    except assistant.NothingFoundError:
        await status.edit_text(texts.NOTHING_FOUND)
        return
    except LLMError as exc:
        # Подробности нужны администратору, ученику их показывать незачем.
        log.error("Модель недоступна: %s", exc)
        await status.edit_text(texts.MODEL_ERROR)
        return
    finally:
        _busy.discard(user_id)

    text = to_telegram_html(reply.content)
    if reply.suggestion:
        text += texts.LESSON_HINT.format(topic=html.escape(reply.suggestion[1]))
    await send_answer(update, status, text, keyboards.answer(reply, lesson_topic_id))


async def answer_question(update: Update, question: str, mode: str) -> None:
    if len(question) > MAX_QUESTION:
        await update.effective_chat.send_message(texts.QUESTION_TOO_LONG.format(limit=MAX_QUESTION))
        return

    tg_user = update.effective_user
    if mode == "compare":
        status_text = texts.COMPARING
    else:
        edition = await asyncio.to_thread(_edition, tg_user.id, tg_user.first_name)
        status_text = texts.SEARCHING.format(edition=edition)
    await run_assistant(
        update, status_text, lambda: _ask(tg_user.id, tg_user.first_name, question, mode)
    )


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Любой текст без команды считается вопросом к ассистенту."""
    mode = "compare" if context.user_data.pop("compare_next", False) else "question"
    await answer_question(update, update.message.text.strip(), mode)


async def compare(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Команда /compare с вопросом сразу сравнивает, без вопроса ждёт его следующим сообщением."""
    question = " ".join(context.args or []).strip()
    if question:
        await answer_question(update, question, "compare")
    else:
        await compare_screen(update, context)


async def compare_screen(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await answer_query(update)
    context.user_data["compare_next"] = True
    await show_screen(update, texts.COMPARE_PROMPT, keyboards.back_to_menu())


async def compare_answer(update: Update, _context: ContextTypes.DEFAULT_TYPE) -> None:
    """Кнопка под ответом: задать тот же вопрос в режиме сравнения редакций."""
    await answer_query(update)
    message_id = int(callback_arg(update))
    question = await asyncio.to_thread(_question, update.effective_user.id, message_id)
    if question is None:
        await update.effective_chat.send_message(texts.COMPARE_SOURCE_MISSING)
        return
    await answer_question(update, question, "compare")


async def show_sources(update: Update, _context: ContextTypes.DEFAULT_TYPE) -> None:
    await answer_query(update)
    message_id = int(callback_arg(update))
    refs = await asyncio.to_thread(_sources, update.effective_user.id, message_id)
    if not refs:
        await update.effective_chat.send_message(texts.SOURCES_EMPTY)
        return

    lines = []
    for number, ref in enumerate(refs, start=1):
        lines.append(
            texts.SOURCE_LINE.format(number=number, title=html.escape(ref.title), pages=ref.pages)
        )
        if ref.section:
            lines.append(texts.SOURCE_SECTION.format(section=html.escape(ref.section)))
    await update.effective_chat.send_message(
        texts.SOURCES.format(sources="\n".join(lines)),
        parse_mode=ParseMode.HTML,
        reply_markup=keyboards.sources([ref.document_id for ref in refs]),
    )


async def show_page(update: Update, _context: ContextTypes.DEFAULT_TYPE) -> None:
    await answer_query(update)
    chat = update.effective_chat
    await chat.send_action(ChatAction.UPLOAD_PHOTO)
    page = await asyncio.to_thread(_page, int(callback_arg(update)))
    if page is None:
        await chat.send_message(texts.PAGE_UNAVAILABLE)
        return

    caption = texts.PAGE_CAPTION.format(title=html.escape(page.title), page=page.page)
    if page.section:
        caption += f"\n<i>{html.escape(page.section)}</i>"
    with page.path.open("rb") as photo:
        await chat.send_photo(photo, caption=caption, parse_mode=ParseMode.HTML)


def register(application: Application) -> None:
    private = filters.ChatType.PRIVATE
    application.add_handler(CommandHandler("compare", compare, filters=private))
    application.add_handler(CallbackQueryHandler(compare_screen, pattern=r"^compare$"))
    application.add_handler(CallbackQueryHandler(compare_answer, pattern=r"^cmp:\d+$"))
    application.add_handler(CallbackQueryHandler(show_sources, pattern=r"^src:\d+$"))
    application.add_handler(CallbackQueryHandler(show_page, pattern=r"^page:\d+$"))
    # Обработчик текста регистрируется последним: он принимает любые сообщения.
    application.add_handler(MessageHandler(private & filters.TEXT & ~filters.COMMAND, on_text))
