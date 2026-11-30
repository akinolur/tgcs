import logging
from pathlib import Path
from typing import Any

import chevron

from tgcs.app_config import DEFAULT_SUMMARY_TEMPLATE
from tgcs.models import Thread
from tgcs.workflows.base import Step

logger = logging.getLogger(__name__)


class PostProcessStep(Step):
    def __init__(
        self,
        template_path: Path | None = None,
    ):
        if template_path is not None and template_path.exists():
            self.template = template_path.read_text(encoding="utf-8")
        else:
            self.template = DEFAULT_SUMMARY_TEMPLATE

    def _get_threads(self, data: Any, context: Any) -> list[Thread]:
        threads: list[Thread] = context["threads"]
        where = f"{context['group_name']} {context['date']}"
        answers = data.get("threads") if isinstance(data, dict) else None
        if not isinstance(answers, list):
            logger.error(f"[{where}] llm answer has no 'threads' list")
            return []
        try:
            thread_names_map = {thread["id"]: thread["name"] for thread in answers}
        except (KeyError, TypeError) as ex:
            logger.error(f"[{where}] malformed thread in llm answer: {ex}")
            return []
        missing = [t.id for t in threads if t.id not in thread_names_map]
        if missing:
            logger.error(
                f"[{where}] llm named {len(thread_names_map)} of {len(threads)} "
                f"threads, missing ids: {missing}"
            )
            return []
        for thread in threads:
            thread.name = thread_names_map[thread.id]
        return threads

    def process(self, data: Any, context: Any) -> str | None:
        logger.debug("PostProcessStep")
        if not data:
            return None
        threads = self._get_threads(data, context)
        if not threads:
            return None
        ctx = {
            "group_name": context["group_name"],
            "date": context["date"],
            "threads": [
                {
                    "name": t.name,
                    "count": t.len,
                    "url": t.url,
                    "thread_id": t.thread_starter_id,
                }
                for t in threads
            ],
        }
        return chevron.render(self.template, ctx)
