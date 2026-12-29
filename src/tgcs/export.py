import json
import os
import re
from collections.abc import Iterable, Iterator
from enum import StrEnum
from typing import assert_never

from tgcs.store import Chat, Store
from tgcs.threads import build_threads

_UNSAFE_CHARS = re.compile(r"(?:[^\w.-]|_)+")


class Split(StrEnum):
    DAILY = "daily"
    NONE = "none"


def chat_folder_name(chat: Chat) -> str:
    slug = _UNSAFE_CHARS.sub("_", chat.name).strip("._")[:50]
    return f"{slug}-{chat.peer}" if slug and slug != chat.peer else chat.peer


def _jsonl(messages: Iterable[dict]) -> Iterator[str]:
    return (json.dumps(m, ensure_ascii=False) + "\n" for m in messages)


def _write(path: str, chunks: Iterable[str]) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp_path = f"{path}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        f.writelines(chunks)
    os.replace(tmp_path, path)


def export_chat(
    store: Store,
    chat: Chat,
    out_dir: str,
    day_from: str | None = None,
    day_to: str | None = None,
    split: Split = Split.DAILY,
    thread_min_msgs: int | None = None,
) -> str:
    """Write one chat as files. tgcs never reads these files back."""
    folder = os.path.join(out_dir, chat_folder_name(chat))
    days = [
        d
        for d in store.days(chat.peer)
        if (day_from is None or d >= day_from) and (day_to is None or d <= day_to)
    ]
    if split is Split.NONE:
        messages = store.messages(chat.peer, day_from, day_to)
        _write(os.path.join(folder, "history.jsonl"), _jsonl(messages))
    elif split is Split.DAILY:
        for day in days:
            messages = store.messages(chat.peer, day, day)
            _write(os.path.join(folder, "history", f"{day}.jsonl"), _jsonl(messages))
    else:
        assert_never(split)
    for day, summary in store.summaries(chat.peer, day_from, day_to):
        _write(os.path.join(folder, "summaries", f"{day}.md"), [summary])
    if thread_min_msgs is not None:
        for day in days:
            for thread in build_threads(store.messages(chat.peer, day, day)):
                if len(thread.messages) < thread_min_msgs:
                    continue
                name = f"{day}-{thread.thread_starter_id}.jsonl"
                _write(os.path.join(folder, "threads", name), _jsonl(thread.messages))
    return folder
