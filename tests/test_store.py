import sqlite3

import pytest

from tgcs.store import (
    SCHEMA_STEPS,
    NewerSchemaError,
    PeerKind,
    Store,
    connect,
    message_day,
    peer_kind,
    upgrade_schema,
)


def test_new_database_gets_the_latest_schema_version(tmp_path):
    # when
    conn = connect(str(tmp_path / "tgcs.db"))

    # then
    assert conn.execute("PRAGMA user_version").fetchone()[0] == len(SCHEMA_STEPS)
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"


def test_opening_the_database_again_keeps_the_data(
    tmp_path, chat_info_factory, message_factory
):
    # given
    path = str(tmp_path / "tgcs.db")
    store = Store(connect(path))
    info = chat_info_factory()
    store.save_chat(info, enable_downloading=True)
    store.save_messages(info.peer, [message_factory(1)])
    store.close()

    # when
    store = Store(connect(path))

    # then
    assert store.message_count(info.peer) == 1


def test_a_database_from_a_newer_tgcs_is_refused():
    # given
    conn = sqlite3.connect(":memory:", isolation_level=None)
    conn.execute(f"PRAGMA user_version = {len(SCHEMA_STEPS) + 1}")

    # when / then
    with pytest.raises(NewerSchemaError):
        upgrade_schema(conn)


@pytest.mark.parametrize(
    ("type_name", "expected"),
    [
        ("User", PeerKind.USER),
        ("Chat", PeerKind.CHAT),
        ("Channel", PeerKind.CHANNEL),
        ("Community", PeerKind.CHANNEL),  # Telegram communities are channel peers
    ],
)
def test_peer_kind_of_a_telegram_type(type_name, expected):
    assert peer_kind(type_name) is expected


def test_day_is_the_utc_date_of_the_message():
    assert message_day("2025-01-01T23:30:00-02:00") == "2025-01-02"


def test_save_messages_counts_only_new_messages(store, chat_factory, message_factory):
    # given
    chat = chat_factory()
    store.save_messages(chat.peer, [message_factory(1), message_factory(2)])

    # when
    new = store.save_messages(chat.peer, [message_factory(2), message_factory(3)])

    # then
    assert new == 1
    assert store.message_count(chat.peer) == 3


def test_an_edited_message_replaces_the_old_text(store, chat_factory, message_factory):
    # given
    chat = chat_factory()
    store.save_messages(chat.peer, [message_factory(1, text="old")])

    # when
    store.save_messages(chat.peer, [message_factory(1, text="new")])

    # then
    assert store.message(chat.peer, 1)["text"] == "new"


def test_a_late_message_goes_into_its_day(store, chat_factory, message_factory):
    # given
    chat = chat_factory()
    store.save_messages(chat.peer, [message_factory(1, "2025-01-01T10:00:00+00:00")])
    store.save_messages(chat.peer, [message_factory(5, "2025-01-02T10:00:00+00:00")])

    # when
    store.save_messages(chat.peer, [message_factory(3, "2025-01-01T11:00:00+00:00")])

    # then
    day = list(store.messages(chat.peer, "2025-01-01", "2025-01-01"))
    assert [m["id"] for m in day] == [1, 3]


def test_a_failed_save_writes_nothing(store, chat_factory, message_factory):
    # given
    chat = chat_factory()

    # when
    with pytest.raises(KeyError):
        store.save_messages(chat.peer, [message_factory(1), {"id": 2}])

    # then
    assert store.message_count(chat.peer) == 0


def test_messages_filter_ignores_the_case_of_non_ascii_text(
    store, chat_factory, message_factory
):
    # given
    chat = chat_factory()
    store.save_messages(
        chat.peer,
        [message_factory(1, text="Grüße aus München"), message_factory(2, text="bye")],
    )

    # when
    found = list(store.messages(chat.peer, grep="MÜNCHEN"))

    # then
    assert [m["id"] for m in found] == [1]


def test_messages_filters_by_text_without_case(store, chat_factory, message_factory):
    # given
    chat = chat_factory()
    store.save_messages(
        chat.peer,
        [message_factory(1, text="Hello Python"), message_factory(2, text="bye")],
    )

    # when
    found = list(store.messages(chat.peer, grep="python"))

    # then
    assert [m["id"] for m in found] == [1]


@pytest.fixture
def chat(store, chat_factory, message_factory):
    chat = chat_factory()
    store.save_messages(
        chat.peer,
        [
            message_factory(1, "2025-01-01T10:00:00+00:00"),
            message_factory(2, "2025-01-02T10:00:00+00:00"),
            message_factory(3, "2025-01-03T10:00:00+00:00"),
        ],
    )
    return chat


def test_only_complete_days_without_a_summary_are_unsummarized(store, chat):
    # given
    store.save_summary(chat.peer, "2025-01-01", "done")

    # when
    days = store.unsummarized_days(chat.peer)

    # then
    assert days == ["2025-01-02"]


def test_the_day_of_the_last_message_is_not_complete(
    store, chat_factory, message_factory
):
    # given
    chat = chat_factory()
    store.save_messages(chat.peer, [message_factory(1)])

    # when / then
    assert store.unsummarized_days(chat.peer) == []


def test_the_summaries_table_appears_with_the_first_summary(store, chat):
    # given
    assert store.summaries(chat.peer) == []
    assert "day_summaries" not in store.schema()

    # when
    store.save_summary(chat.peer, "2025-01-01", "done")

    # then
    assert "day_summaries" in store.schema()
    assert store.summary(chat.peer, "2025-01-01") == "done"


def test_unnotified_summaries_skip_notified_days(store, chat):
    # given
    store.save_summary(chat.peer, "2025-01-01", "one")
    store.save_summary(chat.peer, "2025-01-02", "two")
    store.mark_notified(chat.peer, "2025-01-01")

    # when
    pending = store.summaries(chat.peer, unnotified=True)

    # then
    assert pending == [("2025-01-02", "two")]


def test_find_chats_by_peer_username_and_title(store, chat_factory):
    # given
    chat_factory(tg_id=1, username="Alpha", title="Same")
    chat_factory(tg_id=2, title="Same")

    # when / then
    assert [c.peer for c in store.find_chats("channel2")] == ["channel2"]
    assert [c.peer for c in store.find_chats("@alpha")] == ["channel1"]
    assert [c.peer for c in store.find_chats("alpha")] == ["channel1"]
    assert [c.peer for c in store.find_chats("Same")] == ["channel1", "channel2"]
    assert store.find_chats("@Same") == []


def test_a_title_equal_to_another_username_is_ambiguous(store, chat_factory):
    # given
    chat_factory(tg_id=1, title="Team")
    chat_factory(tg_id=2, username="team", title="Other")

    # when
    found = store.find_chats("Team")

    # then
    assert [c.peer for c in found] == ["channel1", "channel2"]


def test_the_same_id_of_another_peer_kind_is_another_chat(store, chat_factory):
    # when
    chat_factory(tg_id=1, kind=PeerKind.CHANNEL)
    chat_factory(tg_id=1, kind=PeerKind.USER)

    # then
    assert [c.peer for c in store.chats()] == ["channel1", "user1"]


def test_save_chat_keeps_the_summary_flag_and_a_known_access_hash(
    store, chat_factory, chat_info_factory
):
    # given
    chat = chat_factory(access_hash=42)
    store.set_summarization_enabled(chat.peer, False)

    # when
    store.save_chat(
        chat_info_factory(access_hash=None, title="New"), enable_downloading=True
    )

    # then
    saved = store.chat(chat.peer)
    assert saved.access_hash == 42
    assert saved.title == "New"
    assert saved.summarization_enabled is False


@pytest.mark.parametrize(("enable", "expected"), [(True, True), (False, False)])
def test_save_chat_turns_downloading_on_but_never_off(
    enable, expected, store, chat_factory, chat_info_factory
):
    # given
    chat = chat_factory()
    store.set_downloading_enabled(chat.peer, False)

    # when
    store.save_chat(chat_info_factory(), enable_downloading=enable)

    # then
    assert store.chat(chat.peer).downloading_enabled is expected


def test_chat_name_prefers_the_username_then_the_title(store, chat_factory):
    # when
    with_username = chat_factory(tg_id=1, username="alpha", title="A b")
    with_title = chat_factory(tg_id=2, title="Our Group")

    # then
    assert with_username.name == "alpha"
    assert with_title.name == "our_group"


def test_backup_writes_a_readable_copy(tmp_path, store, chat_factory, message_factory):
    # given
    chat = chat_factory()
    store.save_messages(chat.peer, [message_factory(1)])
    target = tmp_path / "copy.db"

    # when
    store.backup(str(target))

    # then
    assert Store(connect(str(target))).message_count(chat.peer) == 1
