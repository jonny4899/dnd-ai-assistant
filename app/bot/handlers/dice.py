"""Броски кубиков: кнопки с готовыми кубиками и команда /roll для своей записи."""

import asyncio

from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes, filters

from app.bot import keyboards, texts
from app.bot.common import answer_query, callback_arg, show_screen
from app.database import SessionLocal
from app.services import dice, users


def _save(telegram_id: int, first_name: str, result: dice.Roll) -> None:
    with SessionLocal() as db:
        dice.save(db, users.get_or_create(db, telegram_id, first_name), result)


def _result_text(result: dice.Roll) -> str:
    if result.dropped is not None:
        details = texts.DICE_DETAILS_D20.format(
            first=result.rolls[0], second=result.rolls[1], kept=result.total
        )
    else:
        details = result.details
        if result.modifier:
            details += f" ({result.modifier:+d})"

    natural = ""
    if result.d20_face == 20:
        natural = texts.NATURAL_20
    elif result.d20_face == 1:
        natural = texts.NATURAL_1
    return texts.DICE_RESULT.format(
        expression=result.expression, details=details, total=result.total, natural=natural
    )


async def show_dice(update: Update, _context: ContextTypes.DEFAULT_TYPE) -> None:
    await answer_query(update)
    await show_screen(update, texts.DICE.format(result=""), keyboards.dice())


async def roll_button(update: Update, _context: ContextTypes.DEFAULT_TYPE) -> None:
    await answer_query(update)
    kind = callback_arg(update)
    if kind == "adv":
        result = dice.roll_d20(advantage=True)
    elif kind == "dis":
        result = dice.roll_d20(advantage=False)
    else:
        result = dice.roll(1, int(kind))

    tg_user = update.effective_user
    await asyncio.to_thread(_save, tg_user.id, tg_user.first_name, result)
    await show_screen(update, texts.DICE.format(result=_result_text(result)), keyboards.dice())


async def roll_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/roll 2к6+3 бросает заданные кубики, /roll без записи открывает экран кубиков."""
    expression = "".join(context.args or [])
    if not expression:
        await show_dice(update, context)
        return
    try:
        count, sides, modifier = dice.parse(expression)
    except dice.DiceError as exc:
        await update.message.reply_text(texts.DICE_ERROR.format(error=exc))
        return

    result = dice.roll(count, sides, modifier)
    tg_user = update.effective_user
    await asyncio.to_thread(_save, tg_user.id, tg_user.first_name, result)
    text = texts.DICE.format(result=_result_text(result))
    await update.message.reply_text(text, parse_mode=ParseMode.HTML, reply_markup=keyboards.dice())


def register(application: Application) -> None:
    private = filters.ChatType.PRIVATE
    application.add_handler(CommandHandler("roll", roll_command, filters=private))
    application.add_handler(CallbackQueryHandler(show_dice, pattern=r"^dice$"))
    application.add_handler(
        CallbackQueryHandler(roll_button, pattern=r"^roll:(4|6|8|10|12|20|100|adv|dis)$")
    )
