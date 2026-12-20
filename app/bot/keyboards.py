"""Инлайн-клавиатуры бота.

Формат callback_data: «действие» или «действие:параметр», например «topic:3».
Экраны меню открываются на месте, то есть бот редактирует то же сообщение.
Кнопки под ответами модели открывают экран новым сообщением, чтобы ответ
не пропал из чата. Такие callback_data заканчиваются на «+».

Цвет кнопок: зелёная для главного действия на экране, красная для выхода
на главную и удаления, остальные основного цвета. Цвета видны в Telegram,
выпущенном после февраля 2026 года, в старых версиях кнопки обычные.
"""

from telegram import InlineKeyboardButton as Button
from telegram import InlineKeyboardMarkup as Markup
from telegram.constants import KeyboardButtonStyle as Style

from app.models import EDITIONS
from app.services.assistant import Reply
from app.services.dice import DICE
from app.services.progress import STATUS_ICONS

MAIN, ACTION, EXIT = Style.PRIMARY, Style.SUCCESS, Style.DANGER

BACK_TO_MENU = Button("🏠 На главную", callback_data="menu", style=EXIT)


def main_menu(edition: str, next_topic: tuple[int, str] | None = None) -> Markup:
    """next_topic: следующая непройденная тема курса (id, название) или None."""
    rows = []
    if next_topic is not None:
        topic_id, title = next_topic
        rows.append(
            [
                Button(
                    f"▶️ Продолжить курс: {title}",
                    callback_data=f"lesson:{topic_id}",
                    style=ACTION,
                )
            ]
        )
    rows += [
        [
            Button("🎓 Курс новичка", callback_data="course", style=MAIN),
            Button("⚖️ Сравнить редакции", callback_data="compare", style=MAIN),
        ],
        [
            Button("🕘 История", callback_data="hist:1", style=MAIN),
            Button("🎲 Кубики", callback_data="dice", style=MAIN),
            Button("👤 Профиль", callback_data="profile", style=MAIN),
        ],
        [
            Button(f"📕 Редакция {edition}", callback_data="edition", style=MAIN),
            Button("ℹ️ Помощь", callback_data="help", style=MAIN),
        ],
        [Button("🆕 Новый диалог", callback_data="new", style=ACTION)],
    ]
    return Markup(rows)


def back_to_menu() -> Markup:
    return Markup([[BACK_TO_MENU]])


def editions(current: str) -> Markup:
    buttons = [
        Button(
            ("✅ " if edition == current else "") + f"Редакция {edition}",
            callback_data=f"ed:{edition}",
            style=ACTION if edition == current else MAIN,
        )
        for edition in EDITIONS
    ]
    return Markup([buttons, [BACK_TO_MENU]])


def answer(reply: Reply, lesson_topic_id: int | None = None) -> Markup:
    """Кнопки под ответом модели."""
    rows = []
    first_row = []
    if reply.source_count:
        first_row.append(
            Button("📚 Источники", callback_data=f"src:{reply.message_id}", style=MAIN)
        )
    if reply.mode == "question":
        first_row.append(
            Button("⚖️ Сравнить редакции", callback_data=f"cmp:{reply.message_id}", style=MAIN)
        )
    if first_row:
        rows.append(first_row)
    if lesson_topic_id is not None:
        rows.append(
            [Button("✅ Тема пройдена", callback_data=f"done:{lesson_topic_id}", style=ACTION)]
        )
    if reply.suggestion:
        topic_id, title = reply.suggestion
        rows.append([Button(f"🎓 Урок: {title}", callback_data=f"lesson:{topic_id}", style=ACTION)])
    rows.append([Button("🏠 На главную", callback_data="menu+", style=EXIT)])
    return Markup(rows)


def sources(document_ids: list[int]) -> Markup:
    """Кнопки с номерами источников, по четыре в ряд."""
    buttons = [
        Button(f"📄 {number}", callback_data=f"page:{document_id}", style=MAIN)
        for number, document_id in enumerate(document_ids, start=1)
    ]
    return Markup([buttons[i : i + 4] for i in range(0, len(buttons), 4)])


def history(items: list[tuple[int, str]], page: int, pages: int) -> Markup:
    """items: список (id ответа, подпись кнопки). Внизу листание страниц."""
    rows = [
        [Button(label, callback_data=f"ans:{message_id}", style=MAIN)]
        for message_id, label in items
    ]
    if pages > 1:
        nav = []
        if page > 1:
            nav.append(Button("◀️", callback_data=f"hist:{page - 1}"))
        nav.append(Button(f"{page} из {pages}", callback_data=f"hist:{page}"))
        if page < pages:
            nav.append(Button("▶️", callback_data=f"hist:{page + 1}"))
        rows.append(nav)
    rows.append([BACK_TO_MENU])
    return Markup(rows)


def course(topics: list[tuple[int, str, str]]) -> Markup:
    """topics: список (id, название, статус). Пройденные темы зелёные."""
    rows = [
        [
            Button(
                f"{STATUS_ICONS[status]} {title}",
                callback_data=f"topic:{topic_id}",
                style=ACTION if status == "completed" else MAIN,
            )
        ]
        for topic_id, title, status in topics
    ]
    rows.append([BACK_TO_MENU])
    return Markup(rows)


def topic(topic_id: int, status: str) -> Markup:
    rows = [[Button("▶️ Начать урок", callback_data=f"lesson:{topic_id}", style=ACTION)]]
    if status == "completed":
        rows.append([Button("↩️ Изучить заново", callback_data=f"reset:{topic_id}", style=MAIN)])
    else:
        rows.append(
            [Button("✅ Отметить пройденной", callback_data=f"mark:{topic_id}", style=MAIN)]
        )
    rows.append(
        [
            Button("⬅️ К списку тем", callback_data="course", style=MAIN),
            BACK_TO_MENU,
        ]
    )
    return Markup(rows)


def next_topic(topic_id: int | None) -> Markup:
    rows = []
    if topic_id is not None:
        rows.append([Button("▶️ Следующий урок", callback_data=f"lesson:{topic_id}", style=ACTION)])
    rows.append([Button("🎓 Все темы", callback_data="course+", style=MAIN)])
    return Markup(rows)


def dice() -> Markup:
    buttons = [Button(f"к{sides}", callback_data=f"roll:{sides}", style=MAIN) for sides in DICE]
    return Markup(
        [
            buttons[:4],
            buttons[4:],
            [
                Button("🎯 к20 с преимуществом", callback_data="roll:adv", style=ACTION),
                Button("💀 к20 с помехой", callback_data="roll:dis", style=EXIT),
            ],
            [BACK_TO_MENU],
        ]
    )


def profile() -> Markup:
    return Markup(
        [
            [
                Button("🕘 История", callback_data="hist:1", style=MAIN),
                Button("🗑 Очистить историю", callback_data="clear"),
            ],
            [BACK_TO_MENU],
        ]
    )


def clear_confirm() -> Markup:
    return Markup(
        [
            [
                Button("Да, удалить", callback_data="clear_yes", style=EXIT),
                Button("Отмена", callback_data="profile", style=MAIN),
            ]
        ]
    )


def admin_users(items: list[tuple[int, str, bool]], page: int, has_next: bool) -> Markup:
    """items: список (id, имя, заблокирован ли). Внизу листание страниц."""
    rows = [
        [
            Button(
                f"💀 {name}" if blocked else name or "без имени",
                callback_data=f"user:{user_id}",
                style=MAIN,
            )
        ]
        for user_id, name, blocked in items
    ]
    nav = []
    if page > 1:
        nav.append(Button("◀️", callback_data=f"users:{page - 1}"))
    if has_next:
        nav.append(Button("▶️", callback_data=f"users:{page + 1}"))
    if nav:
        rows.append(nav)
    rows.append([BACK_TO_MENU])
    return Markup(rows)


def admin_user(user_id: int, blocked: bool) -> Markup:
    if blocked:
        action = Button("Открыть доступ", callback_data=f"unblock:{user_id}", style=ACTION)
    else:
        action = Button("Заблокировать", callback_data=f"block:{user_id}", style=EXIT)
    return Markup([[action], [Button("⬅️ К списку", callback_data="users:1", style=MAIN)]])
