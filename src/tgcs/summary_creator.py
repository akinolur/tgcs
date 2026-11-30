import logging

from tgcs.dates import cutoff
from tgcs.store import Chat, Store
from tgcs.workflows.base import WorkflowExecutor

logger = logging.getLogger(__name__)


class SummaryCreator:
    def __init__(self, store: Store, workflow: WorkflowExecutor):
        self.store = store
        self.workflow = workflow

    def get_unprocessed_dates(self, chat: Chat, last_days=None) -> list[str]:
        since = cutoff(last_days) if last_days is not None else None
        return self.store.unsummarized_days(chat.peer, since)

    def process_unprocessed_dates(self, chat: Chat, n=None, last_days=None):
        unprocessed_dates = self.get_unprocessed_dates(chat, last_days)
        if n is not None:
            unprocessed_dates = unprocessed_dates[:n]
        for day in unprocessed_dates:
            logger.info(f"[{day}] {chat.name}")
            self._process_date(chat, day)

    def _process_date(self, chat: Chat, day: str):
        context = {
            "link_prefix": chat.link_prefix or "",
            "group_name": chat.name,
            "peer": chat.peer,
            "date": day,
        }
        self.workflow.context = context
        messages = list(self.store.messages(chat.peer, day, day))
        summary = self.workflow.run(messages)
        if summary:
            self.store.save_summary(chat.peer, day, summary)
        return summary
