import os
from typing import TYPE_CHECKING

import typer

if TYPE_CHECKING:
    from tgcs.container import Container

app = typer.Typer()

CHAT_HELP = "peer key, @username or title"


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
