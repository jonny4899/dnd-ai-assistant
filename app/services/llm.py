import json
import re

import httpx

from app.config import settings


class LLMError(Exception):
    pass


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
    return _chat(messages)


def choose(messages: list[dict], options: list[str]) -> str:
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
