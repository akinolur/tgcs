import json

import pytest

from tgcs.export import Split, chat_folder_name, export_chat


@pytest.fixture
def chat(store, chat_factory, message_factory):
    chat = chat_factory(tg_id=1, title='Our: "chat"')
    store.save_messages(
        chat.peer,
        [
            message_factory(1, "2025-01-01T10:00:00+00:00"),
            message_factory(2, "2025-01-01T10:01:00+00:00", reply_to=1),
            message_factory(3, "2025-01-02T10:00:00+00:00"),
        ],
    )
    store.save_summary(chat.peer, "2025-01-01", "sum")
    return chat


def _ids(path):
    return [json.loads(line)["id"] for line in path.read_text().splitlines()]


def test_folder_name_has_no_unsafe_characters(store, chat):
    # when / then
    assert chat_folder_name(chat) == "our_chat-channel1"


def test_daily_export_writes_one_file_per_day_and_the_summaries(tmp_path, store, chat):
    # when
    folder = tmp_path / "out" / "our_chat-channel1"
    result = export_chat(store, chat, str(tmp_path / "out"), thread_min_msgs=2)

    # then
    assert result == str(folder)
    assert _ids(folder / "history" / "2025-01-01.jsonl") == [1, 2]
    assert _ids(folder / "history" / "2025-01-02.jsonl") == [3]
    assert (folder / "summaries" / "2025-01-01.md").read_text() == "sum"
    assert _ids(folder / "threads" / "2025-01-01-1.jsonl") == [1, 2]
    assert not (folder / "threads" / "2025-01-02-3.jsonl").exists()


def test_export_without_split_writes_one_file_of_the_range(tmp_path, store, chat):
    # when
    export_chat(store, chat, str(tmp_path), day_from="2025-01-02", split=Split.NONE)

    # then
    assert _ids(tmp_path / "our_chat-channel1" / "history.jsonl") == [3]
    assert not (tmp_path / "our_chat-channel1" / "summaries").exists()


def test_a_failed_export_keeps_the_old_file(tmp_path, store, chat):
    # given
    export_chat(store, chat, str(tmp_path), split=Split.NONE)
    store.conn.execute("UPDATE messages SET data = '{' WHERE id = 3")

    # when
    with pytest.raises(json.JSONDecodeError):
        export_chat(store, chat, str(tmp_path), split=Split.NONE)

    # then
    history = tmp_path / "our_chat-channel1" / "history.jsonl"
    assert _ids(history) == [1, 2, 3]
    assert history.stat().st_mode & 0o777 == 0o600
    assert [p for p in history.parent.iterdir() if p.is_file()] == [history]
