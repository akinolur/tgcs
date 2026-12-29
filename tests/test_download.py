from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from telethon.tl import types

from tgcs.commands.chats import _download_chats
from tgcs.paths import FilePathManager
from tgcs.store import PeerKind
from tgcs.telegram.downloader import TelegramChatHistoryDownloader, input_peer


class FakeMessage:
    """The subset of a telethon message that `_prepare_message` reads."""

    def __init__(self, msg_id, text="hi", at=None):
        self.id = msg_id
        self.message = text
        self.reply_to = None
        self.reply_to_msg_id = None
        self.date = at or datetime.now(timezone.utc)
        self.from_id = types.PeerUser(user_id=7)
        self.sender_id = 7
        self.sender = SimpleNamespace(username="someone")
        self.reactions = None


class FakeClient:
    """Serves a fixed list of messages, honouring `min_id` and `offset_id`."""

    def __init__(self, messages, failing=(), failing_offset=None):
        self.messages = messages
        self.failing = set(failing)
        self.failing_offset = failing_offset
        self.requests = []

    def get_entity(self, peer):
        if getattr(peer, "channel_id", None) in self.failing:
            raise RuntimeError("boom")
        return types.Channel(
            id=peer.channel_id,
            title="Chat",
            photo=types.ChatPhotoEmpty(),
            date=None,
            access_hash=peer.access_hash,
            username="chat",
        )

    def iter_messages(self, entity, limit, offset_date, reverse, **kwargs):
        self.requests.append(kwargs.get("min_id"))
        min_id = kwargs.get("min_id") or 0
        offset_id = kwargs.get("offset_id") or 0
        if offset_id and offset_id == self.failing_offset:
            raise RuntimeError("boom")
        found = [m for m in self.messages if m.id > min_id and m.id > offset_id]
        return found[:limit]


def _downloader(tmp_path, client, store, limit=1000):
    path_manager = FilePathManager(base_path=str(tmp_path / "data"))
    return TelegramChatHistoryDownloader(client, store, path_manager, limit)


def test_download_saves_messages_and_the_last_day_waits(tmp_path, store, chat_factory):
    # given
    yesterday = datetime.now(timezone.utc) - timedelta(days=1)
    client = FakeClient([FakeMessage(1, at=yesterday), FakeMessage(2)])
    downloader = _downloader(tmp_path, client, store)
    chat = chat_factory(tg_id=5)

    # when
    count = downloader.download_chat_history(chat)

    # then
    assert count == 2
    assert store.unsummarized_days(chat.peer) == [yesterday.date().isoformat()]


def test_second_download_asks_only_for_newer_messages(tmp_path, store, chat_factory):
    # given
    old = datetime.now(timezone.utc) - timedelta(days=3)
    client = FakeClient([FakeMessage(1, at=old), FakeMessage(2, at=old)])
    downloader = _downloader(tmp_path, client, store)
    chat = chat_factory(tg_id=5)
    downloader.download_chat_history(chat)
    client.messages.append(FakeMessage(3))

    # when
    count = downloader.download_chat_history(chat)

    # then
    assert count == 1
    assert client.requests == [None, 2]
    assert store.message_count(chat.peer) == 3


def test_download_keeps_flags_of_the_chat(tmp_path, store, chat_factory):
    # given
    downloader = _downloader(tmp_path, FakeClient([FakeMessage(1)]), store)
    chat = chat_factory(tg_id=5)
    store.set_downloading_enabled(chat.peer, False)

    # when
    downloader.download_chat_history(chat)

    # then
    assert not store.chat(chat.peer).downloading_enabled


def test_one_failing_chat_does_not_stop_the_others(tmp_path, store, chat_factory):
    # given
    client = FakeClient([FakeMessage(1)], failing={2})
    chats = [chat_factory(tg_id=n) for n in (1, 2, 3)]
    path_manager = FilePathManager(base_path=str(tmp_path / "data"))

    # when
    failed = _download_chats(client, store, path_manager, chats, days=0)

    # then
    assert failed == 1
    assert [store.message_count(c.peer) for c in chats] == [1, 0, 1]


def test_pages_of_a_failed_download_are_not_saved(tmp_path, store, chat_factory):
    # given
    client = FakeClient([FakeMessage(1), FakeMessage(2)], failing_offset=1)
    downloader = _downloader(tmp_path, client, store, limit=1)
    failed_chat = chat_factory(tg_id=5)
    next_chat = chat_factory(tg_id=6)

    # when
    with pytest.raises(RuntimeError):
        downloader.download_chat_history(failed_chat)
    client.messages = [FakeMessage(8), FakeMessage(9)]
    count = downloader.download_chat_history(next_chat)

    # then
    assert count == 2
    assert store.message_count(failed_chat.peer) == 0
    assert [m["id"] for m in store.messages(next_chat.peer)] == [8, 9]


def test_input_peer_of_each_kind(store, chat_factory):
    # given
    user = chat_factory(tg_id=1, kind=PeerKind.USER)
    group = chat_factory(tg_id=2, kind=PeerKind.CHAT, access_hash=None)
    channel = chat_factory(tg_id=3, access_hash=None)

    # when / then
    assert input_peer(user) == types.InputPeerUser(1, 10)
    assert input_peer(group) == types.InputPeerChat(2)
    assert input_peer(channel) == types.InputPeerChannel(3, 0)
