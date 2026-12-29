import json
import re
import sqlite3
from collections.abc import Generator, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import StrEnum

BUSY_TIMEOUT_SECONDS = 30.0

SCHEMA_STEPS = [
    """
    CREATE TABLE chats (
        peer TEXT PRIMARY KEY,
        kind TEXT NOT NULL CHECK (kind IN ('user', 'chat', 'channel')),
        tg_id INTEGER NOT NULL,
        access_hash INTEGER,
        title TEXT,
        username TEXT,
        link_prefix TEXT,
        downloading_enabled INTEGER NOT NULL DEFAULT 1,
        summarization_enabled INTEGER NOT NULL DEFAULT 1
    );
    CREATE TABLE messages (
        peer TEXT NOT NULL
            REFERENCES chats(peer) ON DELETE CASCADE ON UPDATE CASCADE,
        id INTEGER NOT NULL,
        date TEXT NOT NULL,
        from_id TEXT,
        from_username TEXT,
        reply_to INTEGER,
        text TEXT,
        data TEXT NOT NULL,
        PRIMARY KEY (peer, id)
    );
    CREATE INDEX messages_by_day ON messages (peer, substr(date, 1, 10));
    """,
]

SUMMARIES_TABLE = """
    CREATE TABLE IF NOT EXISTS day_summaries (
        peer TEXT NOT NULL
            REFERENCES chats(peer) ON DELETE CASCADE ON UPDATE CASCADE,
        day TEXT NOT NULL,
        summary TEXT NOT NULL,
        notified_at TEXT,
        PRIMARY KEY (peer, day)
    )
"""

DAY = "substr(date, 1, 10)"

PEER_PATTERN = re.compile(r"^(user|chat|channel)(\d+)$")


class PeerKind(StrEnum):
    USER = "user"
    CHAT = "chat"
    CHANNEL = "channel"


class NewerSchemaError(Exception):
    pass


_KIND_BY_TYPE = {
    "User": PeerKind.USER,
    "UserEmpty": PeerKind.USER,
    "Chat": PeerKind.CHAT,
    "ChatEmpty": PeerKind.CHAT,
    "ChatForbidden": PeerKind.CHAT,
    "Channel": PeerKind.CHANNEL,
    "ChannelForbidden": PeerKind.CHANNEL,
    "Community": PeerKind.CHANNEL,
    "CommunityForbidden": PeerKind.CHANNEL,
}


def peer_kind(type_name: str) -> PeerKind:
    return _KIND_BY_TYPE[type_name]


def peer_key(kind: PeerKind, tg_id: int) -> str:
    return f"{kind}{tg_id}"


def utc_date(date_text: str) -> str:
    return datetime.fromisoformat(date_text).astimezone(timezone.utc).isoformat()


def message_day(date_text: str) -> str:
    return utc_date(date_text)[:10]


def _stamp(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds")


@dataclass
class Chat:
    peer: str
    kind: PeerKind
    tg_id: int
    access_hash: int | None
    title: str | None
    username: str | None
    link_prefix: str | None
    downloading_enabled: bool
    summarization_enabled: bool

    @property
    def name(self) -> str:
        if self.username:
            return self.username
        title = (self.title or "").lower().strip().replace(" ", "_")
        return title or self.peer


@dataclass
class ChatInfo:
    kind: PeerKind
    tg_id: int
    access_hash: int | None
    title: str | None
    username: str | None
    link_prefix: str | None

    @property
    def peer(self) -> str:
        return peer_key(self.kind, self.tg_id)


def _chat(row: sqlite3.Row) -> Chat:
    return Chat(
        peer=row["peer"],
        kind=PeerKind(row["kind"]),
        tg_id=row["tg_id"],
        access_hash=row["access_hash"],
        title=row["title"],
        username=row["username"],
        link_prefix=row["link_prefix"],
        downloading_enabled=bool(row["downloading_enabled"]),
        summarization_enabled=bool(row["summarization_enabled"]),
    )


def _casefold(text: str | None) -> str | None:
    return text.casefold() if text is not None else None


def connect(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(path, timeout=BUSY_TIMEOUT_SECONDS, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.create_function("casefold", 1, _casefold, deterministic=True)
    if path != ":memory:":
        conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    upgrade_schema(conn)
    return conn


def upgrade_schema(conn: sqlite3.Connection) -> None:
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version > len(SCHEMA_STEPS):
        raise NewerSchemaError(
            f"The database has schema version {version}. This tgcs knows "
            f"version {len(SCHEMA_STEPS)} or lower. Upgrade tgcs."
        )
    if version == len(SCHEMA_STEPS):
        return
    conn.execute("BEGIN IMMEDIATE")
    try:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        for number, step in enumerate(SCHEMA_STEPS[version:], start=version + 1):
            for statement in step.split(";"):
                if statement.strip():
                    conn.execute(statement)
            conn.execute(f"PRAGMA user_version = {number}")
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise


class Store:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def close(self) -> None:
        self.conn.close()

    @contextmanager
    def transaction(self) -> Generator[None]:
        if self.conn.in_transaction:
            yield
            return
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            yield
        except BaseException:
            self.conn.execute("ROLLBACK")
            raise
        self.conn.execute("COMMIT")

    def chats(self) -> list[Chat]:
        rows = self.conn.execute("SELECT * FROM chats ORDER BY peer")
        return [_chat(row) for row in rows]

    def chat(self, peer: str) -> Chat | None:
        row = self.conn.execute("SELECT * FROM chats WHERE peer = ?", (peer,))
        found = row.fetchone()
        return _chat(found) if found else None

    def find_chats(self, ref: str) -> list[Chat]:
        if PEER_PATTERN.match(ref):
            chat = self.chat(ref)
            return [chat] if chat else []
        if ref.startswith("@"):
            rows = self.conn.execute(
                "SELECT * FROM chats WHERE lower(username) = lower(?) ORDER BY peer",
                (ref[1:],),
            )
        else:
            rows = self.conn.execute(
                "SELECT * FROM chats WHERE lower(username) = lower(?) OR title = ? "
                "ORDER BY peer",
                (ref, ref),
            )
        return [_chat(row) for row in rows]

    def save_chat(self, info: ChatInfo, *, enable_downloading: bool) -> bool:
        with self.transaction():
            is_new = self.chat(info.peer) is None
            self.conn.execute(
                """
                INSERT INTO chats (
                    peer, kind, tg_id, access_hash, title, username, link_prefix
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (peer) DO UPDATE SET
                    access_hash = coalesce(excluded.access_hash, access_hash),
                    title = excluded.title,
                    username = excluded.username,
                    link_prefix = excluded.link_prefix,
                    downloading_enabled = max(downloading_enabled, ?)
                """,
                (
                    info.peer,
                    str(info.kind),
                    info.tg_id,
                    info.access_hash,
                    info.title,
                    info.username,
                    info.link_prefix,
                    int(enable_downloading),
                ),
            )
            return is_new

    def set_downloading_enabled(self, peer: str, enabled: bool) -> None:
        self.conn.execute(
            "UPDATE chats SET downloading_enabled = ? WHERE peer = ?",
            (int(enabled), peer),
        )

    def set_summarization_enabled(self, peer: str, enabled: bool) -> None:
        self.conn.execute(
            "UPDATE chats SET summarization_enabled = ? WHERE peer = ?",
            (int(enabled), peer),
        )

    def save_messages(self, peer: str, messages: Iterable[dict]) -> int:
        with self.transaction():
            before = self.message_count(peer)
            self.conn.executemany(
                """
                INSERT INTO messages (
                    peer, id, date, from_id, from_username, reply_to, text, data
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (peer, id) DO UPDATE SET
                    date = excluded.date,
                    from_id = excluded.from_id,
                    from_username = excluded.from_username,
                    reply_to = excluded.reply_to,
                    text = excluded.text,
                    data = excluded.data
                """,
                (
                    (
                        peer,
                        message["id"],
                        utc_date(message["date"]),
                        message.get("from_id"),
                        message.get("from_username"),
                        message.get("reply_to_message_id"),
                        message.get("text"),
                        json.dumps(message, ensure_ascii=False),
                    )
                    for message in messages
                ),
            )
            return self.message_count(peer) - before

    def save_pages(self, peer: str, pages: Iterable[list[dict]]) -> int:
        self.conn.execute("CREATE TEMP TABLE IF NOT EXISTS pages (data TEXT NOT NULL)")
        self.conn.execute("DELETE FROM pages")
        for page in pages:
            data = json.dumps(page, ensure_ascii=False)
            self.conn.execute("INSERT INTO pages VALUES (?)", (data,))
            del page, data
        rows = self.conn.execute("SELECT data FROM pages ORDER BY rowid")
        return self.save_messages(peer, (m for row in rows for m in json.loads(row[0])))

    def message_count(self, peer: str) -> int:
        row = self.conn.execute("SELECT count(*) FROM messages WHERE peer = ?", (peer,))
        return row.fetchone()[0]

    def last_message_date(self, peer: str) -> str | None:
        row = self.conn.execute(
            "SELECT max(date) FROM messages WHERE peer = ?", (peer,)
        ).fetchone()
        return row[0]

    def first_date_and_last_id(self, peer: str) -> tuple[str | None, int | None]:
        row = self.conn.execute(
            "SELECT min(date), max(id) FROM messages WHERE peer = ?", (peer,)
        ).fetchone()
        return row[0], row[1]

    def days(self, peer: str) -> list[str]:
        rows = self.conn.execute(
            f"SELECT DISTINCT {DAY} FROM messages WHERE peer = ? ORDER BY 1", (peer,)
        )
        return [row[0] for row in rows]

    def messages(
        self,
        peer: str,
        day_from: str | None = None,
        day_to: str | None = None,
        grep: str | None = None,
    ) -> Iterator[dict]:
        query = "SELECT data FROM messages WHERE peer = ?"
        params: list = [peer]
        if day_from is not None:
            query += f" AND {DAY} >= ?"
            params.append(day_from)
        if day_to is not None:
            query += f" AND {DAY} <= ?"
            params.append(day_to)
        if grep is not None:
            query += " AND instr(casefold(text), ?) > 0"
            params.append(grep.casefold())
        query += " ORDER BY date, id"
        for row in self.conn.execute(query, params):
            yield json.loads(row[0])

    def message(self, peer: str, message_id: int) -> dict | None:
        row = self.conn.execute(
            "SELECT data FROM messages WHERE peer = ? AND id = ?", (peer, message_id)
        ).fetchone()
        return json.loads(row[0]) if row else None

    def day_of(self, peer: str, message_id: int) -> str | None:
        row = self.conn.execute(
            f"SELECT {DAY} FROM messages WHERE peer = ? AND id = ?",
            (peer, message_id),
        ).fetchone()
        return row[0] if row else None

    def _has_summaries(self) -> bool:
        row = self.conn.execute(
            "SELECT 1 FROM sqlite_master WHERE name = 'day_summaries'"
        ).fetchone()
        return row is not None

    def unsummarized_days(self, peer: str, since: str | None = None) -> list[str]:
        """Days with messages and no summary, before the day of the last message."""
        days = self.days(peer)[:-1]
        if since is not None:
            days = [day for day in days if day >= since]
        done = {day for day, _ in self.summaries(peer)}
        return [day for day in days if day not in done]

    def summary(self, peer: str, day: str) -> str | None:
        found = self.summaries(peer, day, day)
        return found[0][1] if found else None

    def save_summary(self, peer: str, day: str, text: str) -> None:
        self.conn.execute(SUMMARIES_TABLE)
        self.conn.execute(
            "INSERT INTO day_summaries (peer, day, summary) VALUES (?, ?, ?) "
            "ON CONFLICT (peer, day) DO UPDATE SET summary = excluded.summary",
            (peer, day, text),
        )

    def summaries(
        self,
        peer: str,
        day_from: str | None = None,
        day_to: str | None = None,
        unnotified: bool = False,
    ) -> list[tuple[str, str]]:
        if not self._has_summaries():
            return []
        query = "SELECT day, summary FROM day_summaries WHERE peer = ?"
        params: list = [peer]
        if day_from is not None:
            query += " AND day >= ?"
            params.append(day_from)
        if day_to is not None:
            query += " AND day <= ?"
            params.append(day_to)
        if unnotified:
            query += " AND notified_at IS NULL"
        query += " ORDER BY day"
        return [(row[0], row[1]) for row in self.conn.execute(query, params)]

    def mark_notified(self, peer: str, day: str) -> None:
        self.conn.execute(
            "UPDATE day_summaries SET notified_at = ? WHERE peer = ? AND day = ?",
            (_stamp(datetime.now(timezone.utc)), peer, day),
        )

    def schema(self) -> str:
        rows = self.conn.execute(
            "SELECT sql FROM sqlite_master WHERE sql IS NOT NULL "
            "AND name NOT LIKE 'sqlite_%' ORDER BY rowid"
        )
        return ";\n\n".join(row[0] for row in rows) + ";\n"

    def backup(self, path: str) -> None:
        self.conn.execute("VACUUM INTO ?", (path,))
