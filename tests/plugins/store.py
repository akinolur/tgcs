from collections.abc import Iterator

import pytest

from tgcs.store import Chat, ChatInfo, PeerKind, Store, connect


@pytest.fixture
def store() -> Iterator[Store]:
    """Empty database in memory."""
    store = Store(connect(":memory:"))
    yield store
    store.close()


def make_chat_info(
    tg_id: int = 1,
    kind: PeerKind = PeerKind.CHANNEL,
    title: str = "Chat",
    username: str | None = None,
    access_hash: int | None = 10,
) -> ChatInfo:
    return ChatInfo(
        kind=kind,
        tg_id=tg_id,
        access_hash=access_hash,
        title=title,
        username=username,
        link_prefix=f"https://t.me/c/{tg_id}/",
    )


def make_message(
    msg_id: int,
    date: str = "2025-01-01T10:00:00+00:00",
    text: str = "hi",
    reply_to: int | None = None,
) -> dict:
    return {
        "id": msg_id,
        "type": "message",
        "date": date,
        "from_username": "someone",
        "from_id": "user7",
        "text": text,
        "reply_to_message_id": reply_to,
        "reactions": {},
    }


class ChatFactory:
    def __init__(self, store: Store) -> None:
        self.store = store

    def __call__(self, **kwargs) -> Chat:
        info = make_chat_info(**kwargs)
        self.store.save_chat(info, enable_downloading=True)
        chat = self.store.chat(info.peer)
        assert chat is not None
        return chat


@pytest.fixture
def chat_info_factory():
    """Chat data as Telegram gives it; not saved."""
    return make_chat_info


@pytest.fixture
def chat_factory(store: Store) -> ChatFactory:
    """Saves a chat in `store` and returns it."""
    return ChatFactory(store)


@pytest.fixture
def message_factory():
    """A message dict in the tgcs format."""
    return make_message
