"""Служебные команды проекта.

python manage.py migrate   - создать или обновить схему базы данных
python manage.py index     - проиндексировать документы из docs/
python manage.py prepare   - миграции и индексация, если книги ещё не проиндексированы
python manage.py invite    - создать код приглашения (--uses 30 --days 14)
python manage.py runbot    - запустить Telegram-бота
"""

import argparse
import sys

from alembic import command
from alembic.config import Config
from sqlalchemy import func, select

from app.config import BASE_DIR
from app.database import OwnerSession
from app.models import Document
from app.services import access
from app.services.indexer import index_all


def migrate(_args) -> None:
    command.upgrade(Config(str(BASE_DIR / "alembic.ini")), "head")
    print("Схема базы данных обновлена.")


def index(_args) -> None:
    with OwnerSession() as db:
        index_all(db)
    print("Индексация завершена.")


def prepare(args) -> None:
    migrate(args)
    with OwnerSession() as db:
        indexed = db.scalar(select(func.count(Document.id)))
    if not indexed:
        index(args)


def invite(args) -> None:
    with OwnerSession() as db:
        code = access.create_code(db, args.uses, args.days)
    print(f"Код приглашения: {code}")
    print(f"Мест: {args.uses}, действует дней: {args.days}. Запишите код, в базе только его хеш.")
    print(f"Ссылка для учеников: https://t.me/ИМЯ_БОТА?start={code}")


def runbot(_args) -> None:
    from app.bot.main import run

    run()


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="Управление проектом «D&D Наставник»")
    commands = parser.add_subparsers(dest="command", required=True)

    commands.add_parser("migrate", help="применить миграции").set_defaults(func=migrate)
    commands.add_parser("index", help="проиндексировать docs/").set_defaults(func=index)
    commands.add_parser("prepare", help="подготовить базу к запуску").set_defaults(func=prepare)
    invite_parser = commands.add_parser("invite", help="создать код приглашения")
    invite_parser.add_argument("--uses", type=int, default=30, help="сколько человек войдёт")
    invite_parser.add_argument("--days", type=int, default=14, help="сколько дней действует")
    invite_parser.set_defaults(func=invite)
    commands.add_parser("runbot", help="запустить Telegram-бота").set_defaults(func=runbot)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
