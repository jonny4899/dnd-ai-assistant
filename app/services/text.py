import re

WORD_RE = re.compile(r"[a-zа-я0-9]+")
DICE_RE = re.compile(r"^d(\d+)$")

SYNONYMS = {
    "hp": "хиты",
    "хп": "хиты",
    "ac": "кд кз класс доспеха защиты",
    "кд": "кз класс доспеха",
    "кз": "кд класс защиты",
    "dc": "сл сложность",
    "dm": "мастер",
    "гм": "мастер",
    "дм": "мастер",
    "дайс": "кость",
    "кубик": "кость",
    "кубики": "кости",
    "кубиков": "костей",
    "xp": "опыт",
    "раса": "вид",
    "расы": "вида",
    "долгий": "продолжительный",
    "атаковать": "атака",
    "доспеха": "защиты",
    "меч": "оружие",
    "колдовать": "сотворение заклинание",
    "кастовать": "сотворение заклинание",
    "каст": "сотворение заклинание",
    "спелл": "заклинание",
    "хил": "лечение",
}

# Частые слова вопросов, которых нет в стоп-словах PostgreSQL («как», «что» и
# подобные он отбрасывает сам). По ним в книге находится что угодно.
STOP_WORDS = set(
    """
    такое такая такие какие каким сколько почему нужно нужен расскажи объясни
    подскажи скажи пожалуйста работает работать работают значит делать делает
    сделать происходит могу можешь бывает дает дают это эта также либо
    подробнее пример проще понял дальше
    the a an of to in is and or what how
    """.split()
)


def clean_text(text: str) -> str:
    text = text.replace("\xad\n", "").replace("\xad", "")
    text = text.replace(" ", " ").replace("\xa0", " ")
    text = text.replace("﻿", "").replace("​", "")
    text = re.sub(r"(?<=[а-яё])-\n(?=[а-яё])", "", text)
    return text


def to_search_query(question: str) -> str:
    words = []
    for word in WORD_RE.findall(question.lower().replace("ё", "е")):
        if word in STOP_WORDS:
            continue
        variants = [word] + SYNONYMS.get(word, "").split()
        dice = DICE_RE.match(word)
        if dice:
            variants.append("к" + dice.group(1))
        for variant in variants:
            if variant not in words:
                words.append(variant)
    # Длинное слово ищется по началу основы (:*), чтобы нашлись и другие его формы.
    return " | ".join(word + ":*" if len(word) >= 5 else word for word in words)


def estimate_tokens(text: str) -> int:
    return max(1, round(len(text) / 3.5))
