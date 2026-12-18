import random

import pytest

from app.services import dice


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("к20", (1, 20, 0)),
        ("2к6+3", (2, 6, 3)),
        ("d8-1", (1, 8, -1)),
        ("3 D 4 + 2", (3, 4, 2)),
        ("1д100", (1, 100, 0)),
    ],
)
def test_parse(expression, expected):
    assert dice.parse(expression) == expected


@pytest.mark.parametrize("expression", ["", "к7", "0к6", "21к6", "к6+500", "бросок"])
def test_parse_rejects_bad_input(expression):
    with pytest.raises(dice.DiceError):
        dice.parse(expression)


def test_roll_sums_dice_and_modifier():
    random.seed(1)
    result = dice.roll(3, 6, 2)
    assert len(result.rolls) == 3
    assert all(1 <= value <= 6 for value in result.rolls)
    assert result.total == sum(result.rolls) + 2
    assert result.expression == "3к6+2"
    assert result.d20_face is None


def test_single_d20_keeps_face():
    result = dice.roll(1, 20)
    assert result.d20_face == result.rolls[0]
    assert result.expression == "к20"


@pytest.mark.parametrize("seed", range(20))
def test_advantage_and_disadvantage(seed):
    random.seed(seed)
    advantage = dice.roll_d20(advantage=True)
    assert advantage.total == max(advantage.rolls) == advantage.d20_face
    assert sorted([advantage.total, advantage.dropped]) == sorted(advantage.rolls)

    disadvantage = dice.roll_d20(advantage=False)
    assert disadvantage.total == min(disadvantage.rolls)
