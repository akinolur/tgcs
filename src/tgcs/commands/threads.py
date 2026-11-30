from datetime import date, timedelta
from enum import StrEnum
from typing import TYPE_CHECKING, Optional

import typer

from tgcs.commands._common import day_range, resolve_chat
from tgcs.threads import build_threads

if TYPE_CHECKING:
    from tgcs.container import Container
    from tgcs.store import Chat, Store

app = typer.Typer(no_args_is_help=True)


class SortBy(StrEnum):
    date = "date"
    count = "count"


def chat_threads(store: "Store", chat: "Chat", day: str, min_msgs: int):
    threads = build_threads(store.messages(chat.peer, day, day))
    threads = [t for t in threads if len(t.messages) >= min_msgs]
    threads.sort(key=lambda t: len(t.messages), reverse=True)
    for t in threads:
        t.link_prefix = chat.link_prefix or ""
    return threads


def select_days(
    store: "Store",
    chat: "Chat",
    date_str: Optional[str],
    from_date: Optional[str],
    to_date: Optional[str],
    days: Optional[int],
) -> list[str]:
    """Days with messages in the selection; the newest day when none is given."""
    selection = day_range(date_str, from_date, to_date, days)
    all_days = store.days(chat.peer)
    if not all_days:
        typer.echo("No history found.")
        raise typer.Exit(code=1)
    if selection is None:
        return all_days[-1:]
    first, last = selection
    selected = [
        d
        for d in all_days
        if (first is None or d >= first) and (last is None or d <= last)
    ]
    if not selected:
        typer.echo("No data for the specified date range.")
        raise typer.Exit(code=1)
    return selected


@app.command(name="ls")
def list_threads(
    ctx: typer.Context,
    chat_ref: str = typer.Option(
        ..., "--chat", "-g", help="peer key, @username or title"
    ),
    date_str: Optional[str] = typer.Option(
        None, "--date", help="single date YYYY-MM-DD"
    ),
    from_date: Optional[str] = typer.Option(
        None, "--from", help="range start YYYY-MM-DD"
    ),
    to_date: Optional[str] = typer.Option(None, "--to", help="range end YYYY-MM-DD"),
    days: Optional[int] = typer.Option(
        None, "--days", min=1, help="last N calendar days, ending today"
    ),
    min_msgs: int = typer.Option(4, "--min-msgs", help="minimum messages per thread"),
    sort_by: SortBy = typer.Option(
        SortBy.date, "--sort", help="sort rows by date or count"
    ),
):
    """List threads for a chat, optionally filtered by date."""
    container: "Container" = ctx.obj
    store = container.store
    chat = resolve_chat(store, chat_ref)
    selected = select_days(store, chat, date_str, from_date, to_date, days)
    _list_threads(store, chat, selected, min_msgs, sort_by)


def _list_threads(
    store: "Store",
    chat: "Chat",
    selected: list[str],
    min_msgs: int,
    sort_by: SortBy,
) -> None:
    rows = []
    for d in selected:
        for t in chat_threads(store, chat, d, min_msgs):
            rows.append((d, str(len(t.messages)), str(t.thread_starter_id), t.url))

    if not rows:
        typer.echo("No threads found.")
        return

    if sort_by == SortBy.count:
        rows.sort(key=lambda r: int(r[1]), reverse=True)

    col_date = max(len("DATE"), *(len(r[0]) for r in rows))
    col_msgs = max(len("MESSAGES"), *(len(r[1]) for r in rows))
    col_root = max(len("ROOT_ID"), *(len(r[2]) for r in rows))
    print(
        f"{'DATE':<{col_date}}  {'MESSAGES':>{col_msgs}}  {'ROOT_ID':>{col_root}}  URL"
    )
    for d, msgs, root_id, url in rows:
        print(f"{d:<{col_date}}  {msgs:>{col_msgs}}  {root_id:>{col_root}}  {url}")


@app.command(name="show")
def show_thread(
    ctx: typer.Context,
    chat_ref: str = typer.Option(
        ..., "--chat", "-g", help="peer key, @username or title"
    ),
    root_id: int = typer.Argument(..., help="root/starter message ID"),
):
    """Print all messages in a thread across dates."""
    container: "Container" = ctx.obj
    store = container.store
    chat = resolve_chat(store, chat_ref)
    for msg in thread_messages(store, chat, root_id):
        sender = msg.get("from_username") or str(msg.get("from_id", "unknown"))
        print(f"[{msg['id']}] {sender}: {msg.get('text', '')}")


def thread_messages(store: "Store", chat: "Chat", root_id: int) -> list[dict]:
    root_day = store.day_of(chat.peer, root_id)
    if root_day is None:
        typer.echo(f"Message {root_id} not found.")
        raise typer.Exit(code=1)

    threads = build_threads(store.messages(chat.peer, root_day, root_day))
    root_thread = next((t for t in threads if t.thread_starter_id == root_id), None)
    if root_thread is None:
        typer.echo(f"Thread with root {root_id} not found.")
        raise typer.Exit(code=1)

    thread_message_ids = {m["id"] for m in root_thread.messages}
    all_messages = list(root_thread.messages)
    later = date_after(root_day)
    for msg in store.messages(chat.peer, day_from=later):
        if msg.get("reply_to_message_id") in thread_message_ids:
            all_messages.append(msg)
            thread_message_ids.add(msg["id"])

    all_messages.sort(key=lambda m: m["date"])
    return all_messages


def date_after(day: str) -> str:
    return (date.fromisoformat(day) + timedelta(days=1)).isoformat()
