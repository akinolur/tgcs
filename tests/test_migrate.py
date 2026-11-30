import json

import pytest

from tgcs.migrate import legacy_chat_folders, migrate_legacy_folders
from tgcs.paths import FilePathManager


def _jsonl(*records):
    return "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records)


def _message(msg_id, day):
    return {
        "id": msg_id,
        "type": "message",
        "date": f"{day}T10:00:00+00:00",
        "from_username": "someone",
        "from_id": "user7",
        "text": f"m{msg_id}",
        "reply_to_message_id": None,
    }


def _legacy_chat(data_dir, name, metadata):
    folder = data_dir / name
    history = folder / "history"
    (history / "2025-01-01").mkdir(parents=True)
    (history / "2025-01-02").mkdir()
    (folder / "metadata.json").write_text(json.dumps(metadata))
    (folder / "additional_requirements.md").write_text("be short")
    (history / "raw_chat_history.jsonl").write_text(
        _jsonl(_message(1, "2025-01-01"), _message(3, "2025-01-03"))
    )
    (history / "2025-01-01" / "history.jsonl").write_text(
        _jsonl(_message(1, "2025-01-01"))
    )
    (history / "2025-01-02" / "history.jsonl").write_text(
        _jsonl(_message(2, "2025-01-02"))
    )
    (history / "2025-01-01" / "summary.md").write_text("sum one")
    (history / "2025-01-01" / "notified").write_text("")
    return folder


def _paths(tmp_path):
    return FilePathManager(
        base_path=str(tmp_path / "data"), chats_config_dir=str(tmp_path / "chats")
    )


def test_migrate_copies_messages_summaries_and_flags(tmp_path, store):
    # given
    paths = _paths(tmp_path)
    _legacy_chat(
        tmp_path / "data",
        "alpha",
        {"id": 5, "access_hash": 9, "title": "Alpha", "enabled": False},
    )

    # when
    report = migrate_legacy_folders(legacy_chat_folders(paths.base_path), store, paths)

    # then
    [item] = report
    assert (item.peer, item.messages, item.summaries) == ("channel5", 3, 1)
    chat = store.chat("channel5")
    assert not chat.downloading_enabled and not chat.summarization_enabled
    assert store.unsummarized_days("channel5") == ["2025-01-02"]
    assert store.summaries("channel5", unnotified=True) == []
    assert (tmp_path / "chats" / "channel5.md").read_text() == "be short"


@pytest.mark.parametrize(
    ("metadata", "flags"),
    [
        ({"downloading_enabled": True, "summarization_enabled": False}, (True, False)),
        ({"downloading_enabled": False, "summarization_enabled": True}, (False, True)),
        ({"enabled": False, "summarization_enabled": True}, (False, True)),
        ({}, (True, True)),
    ],
)
def test_migrate_reads_each_flag(tmp_path, store, metadata, flags):
    # given
    paths = _paths(tmp_path)
    _legacy_chat(tmp_path / "data", "alpha", {"id": 5, "access_hash": 9, **metadata})

    # when
    migrate_legacy_folders(legacy_chat_folders(paths.base_path), store, paths)

    # then
    chat = store.chat("channel5")
    assert (chat.downloading_enabled, chat.summarization_enabled) == flags


@pytest.mark.parametrize(
    ("metadata", "peer"),
    [
        ({"type": "User", "access_hash": 9}, "user5"),
        ({"type": "Channel", "access_hash": 9}, "channel5"),
        ({"type": "Chat"}, "chat5"),
        ({"access_hash": 9}, "channel5"),
        ({}, "chat5"),
    ],
)
def test_migrate_takes_the_peer_kind_from_the_entity_type(
    tmp_path, store, metadata, peer
):
    # given
    paths = _paths(tmp_path)
    _legacy_chat(tmp_path / "data", "alpha", {"id": 5, **metadata})

    # when
    [item] = migrate_legacy_folders(legacy_chat_folders(paths.base_path), store, paths)

    # then
    assert item.peer == peer


def test_a_second_run_gives_the_same_result(tmp_path, store):
    # given
    paths = _paths(tmp_path)
    folder = _legacy_chat(tmp_path / "data", "alpha", {"id": 5, "access_hash": 9})
    migrate_legacy_folders(legacy_chat_folders(paths.base_path), store, paths)

    # when
    migrate_legacy_folders(legacy_chat_folders(paths.base_path), store, paths)

    # then
    assert [c.peer for c in store.chats()] == ["channel5"]
    assert store.message_count("channel5") == 3
    assert (folder / "metadata.json").exists()
