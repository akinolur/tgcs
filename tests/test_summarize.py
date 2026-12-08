from types import SimpleNamespace

from tgcs.commands.summarize import summarize


def test_summarize_all_with_no_enabled_chats_does_not_create_clients(
    tmp_path, store, chat_factory, container
):
    # given
    chat = chat_factory()
    store.set_summarization_enabled(chat.peer, False)
    ctx = SimpleNamespace(invoked_subcommand=None, obj=container)

    # when
    summarize(ctx, chat_ref=None, all=True, tg_notification=True, limit=None, days=None)

    # then
    assert container.requested == []


def test_summarize_with_tg_saves_then_sends_the_summary(
    store, chat_factory, message_factory, cli, tg_client
):
    # given
    chat = chat_factory(username="alpha")
    store.save_messages(
        chat.peer,
        [
            message_factory(n, f"2025-01-01T10:0{n}:00+00:00", reply_to=n - 1 or None)
            for n in (1, 2, 3, 4)
        ]
        + [message_factory(5, "2025-01-02T10:00:00+00:00")],
    )

    # when
    result = cli(["summarize", "--chat", "alpha", "--tg"])

    # then
    assert result.exit_code == 0, result.output
    summary = store.summary(chat.peer, "2025-01-01")
    assert "Greetings" in summary
    assert tg_client.sent == [(111, summary)]
    assert store.summaries(chat.peer, unnotified=True) == []
