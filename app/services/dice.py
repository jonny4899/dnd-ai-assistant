"""Броски кубиков в принятой в D&D записи: «к20», «2к6+3», «d8-1».

Запись «2к6+3» означает: бросить два шестигранных кубика и прибавить 3.
Кроме обычных бросков есть бросок к20 с преимуществом и с помехой: бросаются
два к20, в зачёт идёт больший или меньший результат.
"""

import random
import re
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.models import DiceRoll, User

DICE = (4, 6, 8, 10, 12, 20, 100)
MAX_COUNT = 20
MAX_MODIFIER = 100

# Буква кубика бывает русской («к», «д») или латинской («d», «k»).
_NOTATION = re.compile(r"^(\d*)\s*[кkdд]\s*(\d+)\s*(?:([+-])\s*(\d+))?$", re.IGNORECASE)


class DiceError(ValueError):
    """Запись броска не распознана или выходит за допустимые пределы."""


@dataclass
class Roll:
    expression: str
    rolls: list[int]
    modifier: int
    total: int
    # Значение на к20, которое пошло в зачёт; None, если бросали не один к20.
    d20_face: int | None = None
    # Второй к20, отброшенный при преимуществе или помехе.
    dropped: int | None = None

    @property
    def details(self) -> str:
        return ", ".join(str(value) for value in self.rolls)


def format_expression(count: int, sides: int, modifier: int = 0) -> str:
    expression = f"{count if count > 1 else ''}к{sides}"
    if modifier:
        expression += f"{modifier:+d}"
    return expression


def parse(expression: str) -> tuple[int, int, int]:
    """Разбирает запись броска и возвращает (количество, грани, модификатор)."""
    match = _NOTATION.match(expression.strip())
    if match is None:
        raise DiceError("Не понял запись броска. Пример: 2к6+3")

    count = int(match.group(1) or 1)
    sides = int(match.group(2))
    modifier = int(match.group(4) or 0)
    if match.group(3) == "-":
        modifier = -modifier

    if sides not in DICE:
        allowed = ", ".join(f"к{d}" for d in DICE)
        raise DiceError(f"Такого кубика нет в наборе. Можно: {allowed}")
    if not 1 <= count <= MAX_COUNT:
        raise DiceError(f"За раз можно бросить от 1 до {MAX_COUNT} кубиков")
    if abs(modifier) > MAX_MODIFIER:
        raise DiceError(f"Модификатор должен быть не больше {MAX_MODIFIER} по модулю")
    return count, sides, modifier


def roll(count: int, sides: int, modifier: int = 0) -> Roll:
    rolls = [random.randint(1, sides) for _ in range(count)]
    return Roll(
        expression=format_expression(count, sides, modifier),
        rolls=rolls,
        modifier=modifier,
        total=sum(rolls) + modifier,
        d20_face=rolls[0] if count == 1 and sides == 20 else None,
    )


def roll_d20(advantage: bool) -> Roll:
    """Бросок к20 с преимуществом (advantage=True) или с помехой (False)."""
    first, second = random.randint(1, 20), random.randint(1, 20)
    kept = max(first, second) if advantage else min(first, second)
    dropped = second if kept == first else first
    return Roll(
        expression="к20 с преимуществом" if advantage else "к20 с помехой",
        rolls=[first, second],
        modifier=0,
        total=kept,
        d20_face=kept,
        dropped=dropped,
    )


def save(db: Session, user: User, result: Roll) -> None:
    db.add(
        DiceRoll(
            user_id=user.id,
            expression=result.expression,
            total=result.total,
            details=result.details,
            d20_face=result.d20_face,
        )
    )
    db.commit()
