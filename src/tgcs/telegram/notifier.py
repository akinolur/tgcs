import logging
from typing import TYPE_CHECKING

from tgcs.dates import cutoff

if TYPE_CHECKING:
    from telethon.sync import TelegramClient

    from tgcs.store import Chat, Store


logger = logging.getLogger(__name__)


class Notificator:
    def __init__(self, client: "TelegramClient", store: "Store"):
        self._client = client
        self._store = store

    def load_unnotified_summaries(self, chat: "Chat", last_days=None):
        since = cutoff(last_days) if last_days is not None else None
        return self._store.summaries(chat.peer, day_from=since, unnotified=True)

    def mark_notified(self, peer: str, day: str) -> None:
        self._store.mark_notified(peer, day)

    def send_summary(self, user_id, text) -> bool:
        try:
            self._client.send_message(int(user_id), text, link_preview=False)
            logger.info(f"Message sent to {user_id}")
            return True
        except Exception as e:
            logger.error(f"Failed to send message to {user_id}: {e}")
            return False

    def notify(self, chat: "Chat", user_ids, last_days=None):
        entries = self.load_unnotified_summaries(chat, last_days)
        for day, summary in entries:
            results = [self.send_summary(user_id, summary) for user_id in user_ids]
            # mark notified only when every recipient got it, so a failed send
            # can be retried on the next run
            if results and all(results):
                self.mark_notified(chat.peer, day)
        return len(entries)
