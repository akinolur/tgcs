import os
from types import SimpleNamespace

import pytest
from telethon.tl import types

from tgcs.paths import FilePathManager
from tgcs.telegram.downloader import FolderNotFoundError, TelegramChatHistoryDownloader


class FakeClient:
    """Answers GetDialogFiltersRequest with its folders and get_entity with
    the entity of each input peer."""

    def __init__(self, folders, entities=None):
        self._folders = folders
        self._entities = entities or []

    def __call__(self, request):
        return SimpleNamespace(filters=self._folders)

    def get_entity(self, peer):
        return next(entity for known, entity in self._entities if known == peer)


def _folder(title, include_peers=(), pinned_peers=()):
    folder = types.DialogFilter(
        id=1,
        title=types.TextWithEntities(text=title, entities=[]),
        pinned_peers=list(pinned_peers),
        include_peers=list(include_peers),
        exclude_peers=[],
    )
    return folder


def _downloader(tmp_path, client, store):
    path_manager = FilePathManager(
        base_path=str(tmp_path / "data"), chats_config_dir=str(tmp_path / "chats")
    )
    return TelegramChatHistoryDownloader(client, store, path_manager)


def _channel(tg_id, title, username=None):
    return types.Channel(
        id=tg_id,
        title=title,
        photo=types.ChatPhotoEmpty(),
        date=None,
        access_hash=tg_id * 10,
        username=username,
    )


def test_missing_folder_raises_and_keeps_downloading_enabled(
    tmp_path, store, chat_factory
):
    # given
    downloader = _downloader(tmp_path, FakeClient([_folder("Other")]), store)
    chat = chat_factory()

    # when
    with pytest.raises(FolderNotFoundError) as ex:
        downloader.download_chat_metadata("Typo")

    # then
    assert "'Other'" in str(ex.value)
    assert store.chat(chat.peer).downloading_enabled


def test_empty_folder_does_not_disable_known_chats(tmp_path, store, chat_factory):
    # given
    downloader = _downloader(tmp_path, FakeClient([_folder("Chats")]), store)
    chat = chat_factory()

    # when
    result = downloader.download_chat_metadata("Chats")

    # then
    assert result == {}
    assert store.chat(chat.peer).downloading_enabled


def test_folder_peers_join_pinned_and_included_without_duplicates(tmp_path, store):
    # given
    pinned = types.InputPeerChannel(1, 10)
    user_with_same_id = types.InputPeerUser(1, 20)
    included = types.InputPeerChat(2)
    client = FakeClient(
        [
            _folder(
                "Chats",
                pinned_peers=[pinned],
                include_peers=[
                    types.InputPeerChannel(1, 99),
                    user_with_same_id,
                    included,
                    types.InputPeerSelf(),
                ],
            )
        ]
    )
    downloader = _downloader(tmp_path, client, store)

    # when
    peers = downloader.get_chat_peers_from_folder("Chats")

    # then
    assert peers == [pinned, user_with_same_id, included, types.InputPeerSelf()]


def test_update_saves_folder_chats_and_disables_the_others(
    tmp_path, store, chat_factory
):
    # given
    peer = types.InputPeerChannel(5, 50)
    client = FakeClient(
        [_folder("Chats", include_peers=[peer])],
        [(peer, _channel(5, "Same title", username="five"))],
    )
    downloader = _downloader(tmp_path, client, store)
    old = chat_factory(tg_id=9, title="Same title")
    store.set_summarization_enabled(old.peer, False)

    # when
    result = downloader.download_chat_metadata("Chats")

    # then
    assert result == {"channel5": True}
    five = store.chat("channel5")
    assert (five.username, five.link_prefix) == ("five", "https://t.me/five/")
    assert five.downloading_enabled
    old = store.chat(old.peer)
    assert not old.downloading_enabled
    assert not old.summarization_enabled


def test_update_creates_an_empty_requirements_file_once(tmp_path, store):
    # given
    peer = types.InputPeerChannel(5, 50)
    client = FakeClient(
        [_folder("Chats", include_peers=[peer])], [(peer, _channel(5, "Five"))]
    )
    downloader = _downloader(tmp_path, client, store)
    path = tmp_path / "chats" / "channel5.md"

    # when
    downloader.download_chat_metadata("Chats")
    path.write_text("be short")
    downloader.download_chat_metadata("Chats")

    # then
    assert path.read_text() == "be short"
    assert oct(os.stat(tmp_path / "chats").st_mode)[-3:] == "700"


def test_a_user_gets_a_user_peer_and_full_name(tmp_path, store):
    # given
    peer = types.InputPeerUser(1, 42)
    user = types.User(id=1, access_hash=42, first_name="Alice", last_name="Bobrova")
    client = FakeClient([_folder("Chats", include_peers=[peer])], [(peer, user)])
    downloader = _downloader(tmp_path, client, store)

    # when
    downloader.download_chat_metadata("Chats")

    # then
    saved = store.chat("user1")
    assert (saved.title, saved.name) == (
        "Alice Bobrova",
        "alice_bobrova",
    )


def test_a_basic_group_has_no_username_attribute(tmp_path, store):
    # given
    peer = types.InputPeerChat(3)
    chat = types.Chat(
        id=3, title="Our Group", photo=None, participants_count=2, date=None, version=1
    )
    client = FakeClient([_folder("Chats", include_peers=[peer])], [(peer, chat)])
    downloader = _downloader(tmp_path, client, store)

    # when
    downloader.download_chat_metadata("Chats")

    # then
    saved = store.chat("chat3")
    assert (saved.username, saved.name) == (None, "our_group")
