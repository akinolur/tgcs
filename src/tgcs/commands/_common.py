from datetime import date
from typing import TYPE_CHECKING, Optional

import typer

from tgcs.dates import cutoff

if TYPE_CHECKING:
    from tgcs.store import Chat, Store


def resolve_chat(store: "Store", ref: str) -> "Chat":
    found = store.find_chats(ref)
    if not found:
        typer.echo(f"{ref}: unknown chat. Run 'tgcs chats ls' to see known chats.")
        raise typer.Exit(code=1)
    if len(found) > 1:
        peers = ", ".join(chat.peer for chat in found)
        typer.echo(f"{ref}: more than one chat has this name: {peers}.")
        typer.echo("Use one of these peer keys in --chat.")
        raise typer.Exit(code=1)
    return found[0]


def _check_day(value: str, option: str) -> None:
    try:
        canonical = date.fromisoformat(value).isoformat() == value
    except ValueError:
        canonical = False
    if not canonical:
        typer.echo(f"Error: {option} must be a date in YYYY-MM-DD format.")
        raise typer.Exit(code=1)


def day_range(
    date_str: Optional[str],
    from_date: Optional[str],
    to_date: Optional[str],
    days: Optional[int],
) -> tuple[str | None, str | None] | None:
    """(first, last) day of the selection, or None when no selector is given."""
    selectors_used = sum(
        [
            date_str is not None,
            from_date is not None or to_date is not None,
            days is not None,
        ]
    )
    if selectors_used > 1:
        typer.echo("Error: --date, --from/--to, and --days are mutually exclusive.")
        raise typer.Exit(code=1)
    if (from_date is None) != (to_date is None):
        typer.echo("Error: --from and --to must be used together.")
        raise typer.Exit(code=1)
    if date_str is not None:
        _check_day(date_str, "--date")
        return date_str, date_str
    if from_date is not None and to_date is not None:
        _check_day(from_date, "--from")
        _check_day(to_date, "--to")
        if from_date > to_date:
            typer.echo("Error: --from must not be after --to.")
            raise typer.Exit(code=1)
        return from_date, to_date
    if days is not None:
        return cutoff(days), None
    return None
