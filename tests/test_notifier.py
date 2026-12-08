import pytest

from tgcs.telegram.notifier import Notificator


@pytest.fixture
def chat(store, chat_factory):
    chat = chat_factory()
    store.save_summary(chat.peer, "2025-01-01", "summary")
    return chat


def test_every_configured_user_receives_the_summary(store, chat, tg_client):
    # when
    sent = Notificator(tg_client, store).notify(chat, ["111", "222"])

    # then
    assert sent == 1
    assert [user_id for user_id, _ in tg_client.sent] == [111, 222]
    assert store.summaries(chat.peer, unnotified=True) == []


def test_a_failed_recipient_keeps_the_date_pending(store, chat, tg_client):
    # given
    tg_client.failing = {"222"}

    # when
    Notificator(tg_client, store).notify(chat, ["111", "222"])

    # then
    assert store.summaries(chat.peer, unnotified=True) == [("2025-01-01", "summary")]


def test_a_notified_summary_is_not_sent_again(store, chat, tg_client):
    # given
    notificator = Notificator(tg_client, store)
    notificator.notify(chat, ["111"])
    tg_client.sent.clear()

    # when
    sent = notificator.notify(chat, ["111"])

    # then
    assert sent == 0
    assert tg_client.sent == []
