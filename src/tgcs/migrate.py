import json
import os
import shutil
from collections.abc import Iterator
from dataclasses import dataclass

from tgcs.paths import FilePathManager
from tgcs.store import ChatInfo, PeerKind, Store, peer_kind


@dataclass
class ChatReport:
    folder: str
    peer: str
    messages: int
    summaries: int


def _read_jsonl(path: str) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def _read_messages(paths: list[str]) -> Iterator[dict]:
    for path in paths:
        yield from _read_jsonl(path)


def _kind(metadata: dict) -> PeerKind:
    if metadata.get("type"):
        return peer_kind(metadata["type"])
    return PeerKind.CHANNEL if metadata.get("access_hash") else PeerKind.CHAT


def _flag(metadata: dict, name: str) -> bool:
    return bool(metadata.get(name, metadata.get("enabled", True)))


def _chat_info(metadata: dict) -> ChatInfo:
    access_hash = metadata.get("access_hash")
    return ChatInfo(
        kind=_kind(metadata),
        tg_id=metadata["id"],
        access_hash=access_hash,
        title=metadata.get("title"),
        username=metadata.get("username"),
        link_prefix=metadata.get("link_prefix"),
    )


def _migrate_chat(
    folder: str, store: Store, path_manager: FilePathManager
) -> ChatReport:
    with open(os.path.join(folder, "metadata.json"), encoding="utf-8") as f:
        metadata = json.load(f)
    info = _chat_info(metadata)
    peer = info.peer
    history = os.path.join(folder, "history")
    days = sorted(
        name
        for name in os.listdir(history)
        if os.path.isdir(os.path.join(history, name)) and not name.startswith(".")
    )
    message_files = [
        path
        for path in [
            *(os.path.join(history, day, "history.jsonl") for day in days),
            os.path.join(history, "raw_chat_history.jsonl"),
        ]
        if os.path.isfile(path)
    ]
    summaries = 0
    with store.transaction():
        store.save_chat(info, enable_downloading=False)
        store.set_downloading_enabled(peer, _flag(metadata, "downloading_enabled"))
        store.set_summarization_enabled(peer, _flag(metadata, "summarization_enabled"))
        store.save_messages(peer, _read_messages(message_files))
        for day in days:
            day_folder = os.path.join(history, day)
            summary_file = os.path.join(day_folder, "summary.md")
            if os.path.isfile(summary_file):
                with open(summary_file, encoding="utf-8") as f:
                    store.save_summary(peer, day, f.read())
                summaries += 1
                if os.path.exists(os.path.join(day_folder, "notified")):
                    store.mark_notified(peer, day)
    requirements = os.path.join(folder, "additional_requirements.md")
    target = path_manager.additional_requirements_path(peer)
    if os.path.isfile(requirements) and not os.path.exists(target):
        os.makedirs(os.path.dirname(target), mode=0o700, exist_ok=True)
        shutil.copyfile(requirements, target)
    return ChatReport(folder, peer, store.message_count(peer), summaries)


def legacy_chat_folders(data_dir: str) -> list[str]:
    return sorted(
        os.path.join(data_dir, name)
        for name in os.listdir(data_dir)
        if os.path.isfile(os.path.join(data_dir, name, "metadata.json"))
    )


def migrate_legacy_folders(
    folders: list[str], store: Store, path_manager: FilePathManager
) -> list[ChatReport]:
    """Copy chats from the 0.0.x folders into the store. The folders are not changed."""
    return [_migrate_chat(folder, store, path_manager) for folder in folders]
