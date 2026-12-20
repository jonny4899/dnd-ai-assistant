"""Клиент локальной языковой модели, запущенной в Ollama.

Используется собственный API Ollama (/api/chat), а не OpenAI-совместимый: только
в нём можно задать размер контекста (num_ctx) и выключить режим рассуждений
(think). Модели qwen3.5 по умолчанию сначала рассуждают, и ответ из-за этого
приходит в несколько раз дольше.
"""

import json
import re

import httpx

from app.config import settings


class LLMError(Exception):
    """Модель недоступна или вернула ошибку."""


# Если рассуждения всё же попадут в текст ответа, их нужно вырезать.
_THINK_BLOCK = re.compile(r"<think>.*?</think>", re.DOTALL)


def _options() -> dict:
    return {"num_ctx": settings.ollama_num_ctx, "temperature": settings.llm_temperature}


def _post(path: str, payload: dict) -> dict:
    try:
        response = httpx.post(
            settings.ollama_url + path, json=payload, timeout=settings.llm_timeout
        )
    except httpx.HTTPError as exc:
        raise LLMError("не удалось подключиться к Ollama, проверьте, что она запущена") from exc

    if response.status_code == 404:
        raise LLMError(
            f"модель {settings.ollama_model} не скачана, выполните: "
            f"ollama pull {settings.ollama_model}"
        )
    if response.is_error:
        raise LLMError(f"Ollama вернула ошибку {response.status_code}: {response.text[:200]}")
    return response.json()


def _chat(messages: list[dict], **extra) -> str:
    payload = {
        "model": settings.ollama_model,
        "messages": messages,
        "stream": False,
        "think": False,
        "keep_alive": settings.ollama_keep_alive,
        "options": _options(),
    }
    data = _post("/api/chat", payload | extra)
    content = data.get("message", {}).get("content", "")
    content = _THINK_BLOCK.sub("", content).strip()
    if not content:
        raise LLMError("модель вернула пустой ответ")
    return content


def complete(messages: list[dict]) -> str:
    """Отправляет диалог модели и возвращает текст ответа."""
    return _chat(messages)


def choose(messages: list[dict], options: list[str]) -> str:
    """Просит модель выбрать один вариант из списка. Другого текста она вернуть не может."""
    schema = {
        "type": "object",
        "properties": {"answer": {"type": "string", "enum": options}},
        "required": ["answer"],
    }
    content = _chat(messages, format=schema, options=_options() | {"temperature": 0})
    try:
        return json.loads(content)["answer"]
    except (ValueError, KeyError) as exc:
        raise LLMError("модель вернула ответ не в том формате") from exc


def warm_up() -> None:
    """Загружает модель в память заранее, чтобы первый ученик не ждал загрузки."""
    # Параметры те же, что в complete(), иначе Ollama перезагрузит модель
    # при первом же вопросе.
    _post(
        "/api/generate",
        {
            "model": settings.ollama_model,
            "keep_alive": settings.ollama_keep_alive,
            "options": _options(),
        },
    )
