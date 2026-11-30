import json
from types import SimpleNamespace

import pytest


class FakeLLM:
    """Names thread 1 "Greetings"; records each prompt."""

    def __init__(self) -> None:
        self.calls = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(self, model, messages, response_format):
        self.calls.append(messages[1]["content"])
        answer = {"threads": [{"id": 1, "name": "Greetings"}]}
        message = SimpleNamespace(content=json.dumps(answer))
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])


class FakeTgClient:
    """Records sends; raises for the recipients listed in `failing`."""

    def __init__(self) -> None:
        self.failing = set()
        self.sent = []

    def send_message(self, user_id, text, link_preview=False):
        if str(user_id) in self.failing:
            raise RuntimeError("blocked")
        self.sent.append((user_id, text))


@pytest.fixture
def llm() -> FakeLLM:
    """LLM client that answers without the network."""
    return FakeLLM()


@pytest.fixture
def tg_client() -> FakeTgClient:
    """Telegram bot client that records messages."""
    return FakeTgClient()
