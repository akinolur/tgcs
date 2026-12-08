import json

import pytest


@pytest.fixture(autouse=True)
def _chats(store, chat_factory, message_factory):
    alpha = chat_factory(tg_id=1, username="alpha", title="Same")
    chat_factory(tg_id=2, title="Same")
    store.save_messages(
        alpha.peer,
        [
            message_factory(1, "2025-01-01T10:00:00+00:00", "Hello Python"),
            message_factory(2, "2025-01-01T10:01:00+00:00", "reply", reply_to=1),
            message_factory(3, "2025-01-02T09:00:00+00:00", "later", reply_to=2),
            message_factory(4, "2025-01-02T10:00:00+00:00", "other"),
        ],
    )
    store.save_summary(alpha.peer, "2025-01-01", "first")
    store.save_summary(alpha.peer, "2025-01-02", "second")


@pytest.mark.parametrize(
    "args",
    [
        ["summarize", "--chat", "missing"],
        ["notification", "--chat", "missing"],
        ["threads", "ls", "--chat", "missing"],
        ["messages", "--chat", "missing"],
        ["chats", "download", "missing"],
    ],
)
def test_unknown_chat_exits_with_an_error(args, cli):
    # when
    result = cli(args)

    # then
    assert result.exit_code == 1
    assert "missing: unknown chat" in result.output


def test_export_with_an_empty_chat_is_an_error(cli, tmp_path):
    # when
    result = cli(["export", "-o", str(tmp_path / "out"), "--chat", ""])

    # then
    assert result.exit_code == 1
    assert not (tmp_path / "out").exists()


def test_an_ambiguous_title_lists_the_peer_keys(cli):
    # when
    result = cli(["threads", "ls", "--chat", "Same"])

    # then
    assert result.exit_code == 1
    assert "channel1, channel2" in result.output


def test_chats_ls_as_json(cli):
    # when
    result = cli(["chats", "ls", "--format", "json"])

    # then
    rows = json.loads(result.output)
    assert rows[0] == {
        "peer": "channel1",
        "username": "alpha",
        "title": "Same",
        "download": True,
        "summary": True,
        "last_message": "2025-01-02 10:00",
        "messages": 4,
    }
    assert rows[1]["last_message"] is None


def test_chats_set_turns_off_summarization(store, cli):
    # when
    result = cli(["chats", "set", "@alpha", "--no-summary"])

    # then
    assert result.exit_code == 0
    assert not store.chat("channel1").summarization_enabled


def test_messages_default_to_the_newest_day(cli):
    # when
    result = cli(["messages", "--chat", "alpha"])

    # then
    assert [json.loads(line)["id"] for line in result.output.splitlines()] == [3, 4]


def test_messages_grep_searches_all_days_as_markdown(cli):
    # when
    result = cli(
        ["messages", "--chat", "channel1", "--grep", "python", "--format", "md"],
    )

    # then
    assert result.output == "- [1] 2025-01-01 10:00 someone: Hello Python\n"


def test_summaries_default_to_the_newest_one(cli):
    # when
    result = cli(["summaries", "--chat", "alpha"])

    # then
    assert result.output == "second\n"


def test_summaries_of_a_range(cli):
    # when
    result = cli(
        ["summaries", "--chat", "alpha", "--from", "2025-01-01", "--to", "2025-01-02"],
    )

    # then
    assert result.output == "first\n\nsecond\n"


@pytest.mark.parametrize("value", ["01.01.2025", "20250101"])
def test_a_bad_date_is_an_error(cli, value):
    # when
    result = cli(["threads", "ls", "--chat", "alpha", "--date", value])

    # then
    assert result.exit_code == 1
    assert "YYYY-MM-DD" in result.output


def test_from_after_to_is_an_error(cli):
    # when
    result = cli(
        [
            "threads",
            "ls",
            "--chat",
            "alpha",
            "--from",
            "2025-01-02",
            "--to",
            "2025-01-01",
        ],
    )

    # then
    assert result.exit_code == 1
    assert "--from must not be after --to" in result.output


def test_threads_ls_of_one_day(cli):
    # when
    result = cli(
        ["threads", "ls", "--chat", "alpha", "--date", "2025-01-01", "--min-msgs", "2"],
    )

    # then
    assert result.output.splitlines()[1].split() == [
        "2025-01-01",
        "2",
        "1",
        "https://t.me/c/1/1/",
    ]


def test_threads_show_follows_replies_into_later_days(cli):
    # when
    result = cli(["threads", "show", "--chat", "alpha", "1"])

    # then
    assert result.output.splitlines() == [
        "[1] someone: Hello Python",
        "[2] someone: reply",
        "[3] someone: later",
    ]


def test_schema_prints_the_tables(cli):
    # when
    result = cli(["schema"])

    # then
    assert "CREATE TABLE messages" in result.output
