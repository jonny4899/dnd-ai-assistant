"""Общие функции обработчиков: показ экранов и отправка длинных ответов."""

import html
import logging
import re

from telegram import InlineKeyboardMarkup, Message, Update
from telegram.constants import ParseMode
from telegram.error import BadRequest

from app.bot.formatting import split_message

log = logging.getLogger(__name__)


async def answer_query(update: Update, text: str | None = None) -> None:
    """Отвечает на нажатие кнопки, чтобы у неё пропали «часики». Для команд ничего не делает."""
    if update.callback_query is not None:
        await update.callback_query.answer(text)


def callback_arg(update: Update) -> str:
    """Параметр из callback_data: для «topic:3» вернёт «3»."""
    data = update.callback_query.data or ""
    return data.partition(":")[2].rstrip("+")


def opens_new_message(update: Update) -> bool:
    """Кнопка под ответом модели открывает экран новым сообщением (см. keyboards.py)."""
    query = update.callback_query
    return query is None or (query.data or "").endswith("+")


async def show_screen(update: Update, text: str, markup: InlineKeyboardMarkup | None) -> None:
    """Показывает экран меню: редактирует сообщение с кнопкой или отправляет новое."""
    if not opens_new_message(update):
        try:
            await update.callback_query.edit_message_text(
                text, parse_mode=ParseMode.HTML, reply_markup=markup
            )
            return
        except BadRequest as exc:
            # Нажали ту же кнопку ещё раз: экран уже такой, менять нечего.
            if "not modified" in str(exc):
                return
            # Сообщение с фото или слишком старое, его не отредактировать.
            log.debug("Экран не отредактирован: %s", exc)
    await update.effective_chat.send_message(text, parse_mode=ParseMode.HTML, reply_markup=markup)


def _plain_text(html_text: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", html_text))


async def send_answer(
    update: Update,
    status: Message | None,
    text: str,
    markup: InlineKeyboardMarkup | None,
) -> None:
    """Выводит ответ на место сообщения «Ищу ответ…», длинный ответ делит на части."""
    parts = split_message(text)
    for number, part in enumerate(parts):
        # Первая часть заменяет статус, остальные приходят следом, кнопки под последней.
        if number == 0 and status is not None:
            send = status.edit_text
        else:
            send = update.effective_chat.send_message
        part_markup = markup if number == len(parts) - 1 else None
        try:
            await send(part, parse_mode=ParseMode.HTML, reply_markup=part_markup)
        except BadRequest as exc:
            log.warning("Telegram не принял разметку ответа: %s", exc)
            await send(_plain_text(part), reply_markup=part_markup)
