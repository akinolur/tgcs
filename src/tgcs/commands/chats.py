import json
import logging
from datetime import datetime, timezone
from enum import StrEnum
from typing import TYPE_CHECKING, Optional, assert_never

import typer

from tgcs.commands._common import resolve_chat

if TYPE_CHECKING:
    from tgcs.container import Container
    from tgcs.paths import FilePathManager
    from tgcs.store import Chat, Store

logger = logging.getLogger(__name__)

app = typer.Typer(no_args_is_help=True)


class OutputFormat(StrEnum):
    TABLE = "table"
    JSON = "json"


@app.command(name="ls")
def get_chats(
    ctx: typer.Context,
    output_format: OutputFormat = typer.Option(
        OutputFormat.TABLE, "--format", help="output format"
    ),
):
    """List known chats with status and message counts."""
    container: "Container" = ctx.obj
    _get_chats(container.store, output_format)


def _format_last(date_text: Optional[str]) -> Optional[str]:
    if date_text is None:
        return None
    moment = datetime.fromisoformat(date_text).astimezone(timezone.utc)
    return moment.strftime("%Y-%m-%d %H:%M")


def _get_chats(
    store: "Store", output_format: OutputFormat = OutputFormat.TABLE
) -> None:
    rows = [
        {
            "peer": chat.peer,
            "username": chat.username,
            "title": chat.title,
            "download": chat.downloading_enabled,
            "summary": chat.summarization_enabled,
            "last_message": _format_last(store.last_message_date(chat.peer)),
            "messages": store.message_count(chat.peer),
        }
        for chat in store.chats()
    ]
    if output_format is OutputFormat.JSON:
        print(json.dumps(rows, indent=2, ensure_ascii=False))
    elif output_format is OutputFormat.TABLE:
        _print_table(rows)
    else:
        assert_never(output_format)


_COLUMNS = [
    ("PEER", "peer", "<"),
    ("USERNAME", "username", "<"),
    ("DOWNLOAD", "download", "<"),
    ("SUMMARY", "summary", "<"),
    ("LAST MESSAGE", "last_message", "<"),
    ("MESSAGES", "messages", ">"),
    ("TITLE", "title", "<"),
]


def _cell(value) -> str:
    if value is None:
        return "-"
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _print_table(rows: list[dict]) -> None:
    widths = [
        max(len(header), *(len(_cell(r[key])) for r in rows)) if rows else len(header)
        for header, key, _ in _COLUMNS
    ]
    cells = [[header for header, _, _ in _COLUMNS]]
    cells += [[_cell(r[key]) for _, key, _ in _COLUMNS] for r in rows]
    for line in cells:
        print(
            "  ".join(
                f"{value:{align}{width}}"
                for value, width, (_, _, align) in zip(line, widths, _COLUMNS)
            ).rstrip()
        )


@app.command(name="update")
def get_chats_metadata(ctx: typer.Context):
    """Fetch chat metadata from Telegram folder."""
    container: "Container" = ctx.obj
    group_folder = container.cfg.group_folder
    if not group_folder:
        typer.echo(f"telegram.group_folder is not set. Edit {container.config_path}.")
        raise typer.Exit(code=1)
    from tgcs.telegram.downloader import (
        FolderNotFoundError,
        TelegramChatHistoryDownloader,
    )

    store = container.store
    tg_downloader = TelegramChatHistoryDownloader(
        container.user_client, store, container.path_manager
    )
    try:
        saved = tg_downloader.download_chat_metadata(group_folder)
    except FolderNotFoundError as ex:
        typer.echo(str(ex))
        typer.echo(f"Fix telegram.group_folder in {container.config_path}.")
        raise typer.Exit(code=1) from ex
    logger.info("Metadata downloaded:\n" + "\n".join(saved))


@app.command(name="download")
def download(
    ctx: typer.Context,
    chat_ref: str = typer.Argument(
        None, metavar="CHAT", help="peer key, @username or title"
    ),
    all: bool = typer.Option(False, "--all", "-a"),
    days: int = typer.Option(
        None,
        "--days",
        "-d",
        min=0,
        help="Number of previous days to download (overrides settings.previous_days)",
    ),
):
    """Download recent message history for one or all chats."""
    container: "Container" = ctx.obj
    previous_days = days if days is not None else container.cfg.previous_days
    if not chat_ref and not all:
        typer.echo("You must specify either a chat or --all.")
        raise typer.Exit(code=1)
    store = container.store
    if all:
        chats = [chat for chat in store.chats() if chat.downloading_enabled]
        if not chats:
            logger.warning(
                "No chats with downloading enabled. Run 'tgcs chats update'."
            )
            return
    else:
        chats = [resolve_chat(store, chat_ref)]
    failed = _download_chats(
        container.user_client, store, container.path_manager, chats, previous_days
    )
    if failed:
        typer.echo(f"{failed} chat(s) failed to download.", err=True)
        raise typer.Exit(code=1)


def _download_chats(
    user_client,
    store: "Store",
    path_manager: "FilePathManager",
    chats: list["Chat"],
    days: int,
) -> int:
    from tgcs.telegram.downloader import TelegramChatHistoryDownloader

    tg_downloader = TelegramChatHistoryDownloader(user_client, store, path_manager)
    return sum(0 if _download_one(tg_downloader, chat, days) else 1 for chat in chats)


def _download_one(tg_downloader, chat: "Chat", days: int) -> bool:
    """Download one chat. Never raises, so one bad chat cannot stop the rest."""
    try:
        count = tg_downloader.download_chat_history(chat, days)
        logger.info(f"{chat.name}: {count} new messages")
        return True
    except Exception as ex:
        logger.error(f"{chat.name}: {ex}")
        return False


@app.command(name="set")
def set_flags(
    ctx: typer.Context,
    chat_ref: str = typer.Argument(
        ..., metavar="CHAT", help="peer key, @username or title"
    ),
    summary: Optional[bool] = typer.Option(
        None, "--summary/--no-summary", help="summarize this chat"
    ),
):
    """Change the flags of a chat."""
    container: "Container" = ctx.obj
    store = container.store
    chat = resolve_chat(store, chat_ref)
    if summary is None:
        typer.echo("Nothing to change. Use --summary or --no-summary.")
        raise typer.Exit(code=1)
    store.set_summarization_enabled(chat.peer, summary)
    typer.echo(f"{chat.peer}: summary set to {str(summary).lower()}")
