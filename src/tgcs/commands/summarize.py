import logging
from typing import TYPE_CHECKING

import typer

from tgcs.commands._common import resolve_chat

if TYPE_CHECKING:
    from pathlib import Path

    from openai import OpenAI

    from tgcs.container import Container
    from tgcs.paths import FilePathManager
    from tgcs.store import Chat, Store
    from tgcs.telegram.notifier import Notificator

logger = logging.getLogger(__name__)

app = typer.Typer(no_args_is_help=True)


@app.callback(invoke_without_command=True)
def summarize(
    ctx: typer.Context,
    chat_ref: str = typer.Option(
        None, "--chat", "-g", help="peer key, @username or title"
    ),
    all: bool = typer.Option(False, "--all", "-a", help="Summarize all chats."),
    tg_notification: bool = typer.Option(False, "--tg"),
    limit: int | None = None,
    days: int | None = typer.Option(
        None,
        "--days",
        "-d",
        min=1,
        help="Only summarize the last N calendar days, ending today",
    ),
):
    """Generate LLM summaries for unprocessed dates."""
    if ctx.invoked_subcommand is not None:
        return
    container: "Container" = ctx.obj
    if all and chat_ref:
        typer.echo("You can't specify both --all and --chat.")
        raise typer.Exit(code=1)
    if not all and not chat_ref:
        typer.echo("You must specify either --chat or --all.")
        raise typer.Exit(code=1)
    store = container.store
    if all:
        logger.info("Summarizing all chats")
        chats = [chat for chat in store.chats() if chat.summarization_enabled]
        if not chats:
            return
    else:
        chats = [resolve_chat(store, chat_ref)]
    notificator = None
    if tg_notification:
        from tgcs.telegram.notifier import Notificator

        if not container.cfg.tg_users:
            raise SystemExit(
                f"telegram_bot.tg_users is not set. Edit {container.config_path}."
            )
        notificator = Notificator(container.bot_client, store)
    for chat in chats:
        logger.info(f"Summarizing chat: {chat.name}")
        _summarize_chat(
            path_manager=container.path_manager,
            store=store,
            notificator=notificator,
            model=container.cfg.llm_model,
            llm_client=container.llm_client,
            template_path=container.cfg.summary_template_path,
            users=container.cfg.tg_users,
            chat=chat,
            limit=limit,
            days=days,
        )


@app.command()
def preview(ctx: typer.Context):
    """Render the summary template with sample data.

    Useful for testing custom templates.
    """
    import chevron

    from tgcs.app_config import DEFAULT_SUMMARY_TEMPLATE

    container: "Container" = ctx.obj
    path = container.cfg.summary_template_path
    if path and path.exists():
        template = path.read_text(encoding="utf-8")
        typer.echo(f"Template: {path}\n")
    else:
        template = DEFAULT_SUMMARY_TEMPLATE
        typer.echo("Template: built-in default\n")

    sample = {
        "group_name": "my_group",
        "date": "2025-01-01",
        "threads": [
            {
                "name": "First topic",
                "count": 12,
                "url": "https://t.me/my_group/100/",
                "thread_id": 100,
            },
            {
                "name": "Second topic",
                "count": 5,
                "url": "https://t.me/my_group/200/",
                "thread_id": 200,
            },
            {
                "name": "Third topic",
                "count": 3,
                "url": "https://t.me/my_group/300/",
                "thread_id": 300,
            },
        ],
    }
    try:
        typer.echo(chevron.render(template, sample))
    except Exception as e:
        typer.echo(f"Error rendering template: {e}", err=True)
        raise typer.Exit(code=1)


def _summarize_chat(
    path_manager: "FilePathManager",
    store: "Store",
    notificator: "Notificator | None",
    model: str | None,
    llm_client: "OpenAI",
    template_path: "Path | None",
    users: list[str],
    chat: "Chat",
    limit: int | None,
    days: int | None = None,
) -> None:
    from tgcs.summary_creator import SummaryCreator
    from tgcs.workflows.pipelines import thread_workflow

    workflow = thread_workflow(
        path_manager=path_manager,
        model=model,
        llm_client=llm_client,
        template_path=template_path,
    )
    SummaryCreator(store, workflow).process_unprocessed_dates(
        chat, limit, last_days=days
    )
    if notificator is not None:
        notificator.notify(chat, users, last_days=days)
