"""Клиент Ollama проверяется с подменённым httpx.post, без запуска модели."""

import httpx
import pytest

from app.config import settings
from app.services import llm


class FakeResponse:
    def __init__(self, status_code: int, data: dict | None = None):
        self.status_code = status_code
        self._data = data or {}
        self.text = str(self._data)

    @property
    def is_error(self) -> bool:
        return self.status_code >= 400

    def json(self) -> dict:
        return self._data


def test_request_disables_thinking_and_sets_context(monkeypatch):
    sent = {}

    def post(url, json, timeout):
        sent.update(url=url, payload=json)
        return FakeResponse(200, {"message": {"content": "<think>черновик</think>Ответ [1]."}})

    monkeypatch.setattr(httpx, "post", post)
    assert llm.complete([{"role": "user", "content": "Вопрос"}]) == "Ответ [1]."

    payload = sent["payload"]
    assert sent["url"].endswith("/api/chat")
    assert payload["model"] == settings.ollama_model
    assert payload["think"] is False
    assert payload["stream"] is False
    assert payload["options"]["num_ctx"] == settings.ollama_num_ctx


def test_missing_model_gives_clear_error(monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda *a, **k: FakeResponse(404))
    with pytest.raises(llm.LLMError, match="ollama pull"):
        llm.complete([])


def test_connection_error(monkeypatch):
    def post(*_args, **_kwargs):
        raise httpx.ConnectError("refused")

    monkeypatch.setattr(httpx, "post", post)
    with pytest.raises(llm.LLMError, match="Ollama"):
        llm.complete([])


def test_empty_answer_is_an_error(monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda *a, **k: FakeResponse(200, {"message": {}}))
    with pytest.raises(llm.LLMError):
        llm.complete([])
