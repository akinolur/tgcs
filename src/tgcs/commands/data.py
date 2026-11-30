import os
from pathlib import Path
from typing import TYPE_CHECKING, Optional

import typer

from tgcs.commands._common import day_range, resolve_chat

if TYPE_CHECKING:
    from tgcs.container import Container

app = typer.Typer()

CHAT_HELP = "peer key, @username or title"


@app.command(name="export")
def export(
    ctx: typer.Context,
    out_dir: Path = typer.Option(..., "--out", "-o", help="target folder"),
    chat_ref: Optional[str] = typer.Option(
        None, "--chat", "-g", help=f"{CHAT_HELP}; omit for all chats"
    ),
    from_date: Optional[str] = typer.Option(None, "--from", help="YYYY-MM-DD"),
    to_date: Optional[str] = typer.Option(None, "--to", help="YYYY-MM-DD"),
    split: str = typer.Option("daily", "--split", help="daily or none"),
    threads_min: Optional[int] = typer.Option(
        None, "--threads", min=1, help="also write threads with N or more messages"
    ),
):
    """Write chat history and summaries as JSONL and Markdown files."""
    from tgcs.export import Split, export_chat

    try:
        split_mode = Split(split)
    except ValueError:
        typer.echo("Error: --split must be daily or none.")
        raise typer.Exit(code=1) from None
    selection = day_range(None, from_date, to_date, None)
    first, last = selection or (None, None)
    container: "Container" = ctx.obj
    store = container.store
    chats = [resolve_chat(store, chat_ref)] if chat_ref is not None else store.chats()
    for chat in chats:
        folder = export_chat(
            store, chat, str(out_dir), first, last, split_mode, threads_min
        )
        typer.echo(f"{chat.peer}: {folder}")


@app.command(name="backup")
def backup(
    ctx: typer.Context,
    target: Path = typer.Argument(..., help="new database file"),
):
    """Write a consistent copy of the database to a new file."""
    if target.exists():
        typer.echo(f"{target} already exists. Give a new file name.")
        raise typer.Exit(code=1)
    container: "Container" = ctx.obj
    container.store.backup(str(target))
    os.chmod(target, 0o600)
    typer.echo(f"Backup written: {target}")


@app.command(name="migrate")
def migrate(ctx: typer.Context):
    """Copy chat data from the 0.0.x folders into the database."""
    from tgcs.migrate import legacy_chat_folders, migrate_legacy_folders

    container: "Container" = ctx.obj
    path_manager = container.path_manager
    folders = legacy_chat_folders(path_manager.base_path)
    if not folders:
        typer.echo(f"No old chat folders found in {path_manager.base_path}.")
        return
    for item in migrate_legacy_folders(folders, container.store, path_manager):
        typer.echo(
            f"{os.path.basename(item.folder)} -> {item.peer}: "
            f"{item.messages} messages, {item.summaries} summaries"
        )
    typer.echo("The old folders are not changed. Remove them when you are sure.")
