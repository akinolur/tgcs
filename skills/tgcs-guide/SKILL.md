---
name: tgcs-guide
description: Use when user asks about the "tgcs" project - installation, setup, configuration, CLI usage, or actual Telegram chat data (groups and private chats - messages, threads, summaries, activity)
---

## Setup

1. Install the core: `git clone https://github.com/akinolur/tgcs.git && cd tgcs && uv tool install --editable .`
2. Get `api_id` and `api_hash`: [references/obtaining_api_id.md](references/obtaining_api_id.md)
3. `tgcs init` - write the default config
4. Set `api_id` and `api_hash` in `~/.config/tgcs/config.toml`
5. `tgcs auth login` - scan the QR code in Telegram (Settings > Devices > Scan QR). It asks for the 2FA password if set. `tgcs auth status` shows the result
6. In the Telegram client, make a folder `tgcs` (or the `group_folder` value) and put groups and private chats into it
7. `tgcs chats update` - find the chats in the folder
8. `tgcs chats download --all --days 30` - first download

Daily download with cron:
```
0 9 * * * (tgcs chats update && tgcs chats download --all --days 7) 2>&1 | logger -t tgcs
```

Summaries are optional, see [references/summarization.md](references/summarization.md).

## Configuration

**Config file:** `~/.config/tgcs/config.toml` (XDG; override with `--config PATH`)

```toml
# data_dir = "~/.local/share/tgcs" # default

[telegram]
api_id = 12345678
api_hash = "abc123..."
# group_folder = "tgcs" # Telegram folder to sync chats from

[settings]
# previous_days = 0 # default download window: 0 = yesterday and today
```

The `[telegram_bot]` and `[llm]` sections and `summary_template` are for summarization only, see [references/summarization.md](references/summarization.md).

---

## CLI Reference

Entry point: `tgcs`
Global options: `--version/-V`, `--config/-c PATH`, `--verbose/-v`. Add `--help` to any command.

### `tgcs auth`

```bash
tgcs auth login # QR-code login
tgcs auth status # show the session status
```

### Chat reference (`CHAT`)

Every `--chat` option and `chats download CHAT` take one of:
- the peer key from `tgcs chats ls`: `channel123`, `chat123` or `user123` (always unique)
- `@username` (or the bare username)
- the exact title

If a title fits more than one chat, the command stops and lists the peer keys. Use a peer key.

### `tgcs chats`

```bash
tgcs chats ls # peer, username, flags, last message, msg count, title
tgcs chats ls --format json
tgcs chats update # fetch chat metadata from the Telegram folder
tgcs chats download CHAT # download history for one chat
tgcs chats download --all # download all chats with downloading enabled
tgcs chats download --all --days 7 # override settings.previous_days
tgcs chats set CHAT --no-summary # leave it out of summarize --all (--summary to undo)
```

`chats download` exits with code 1 if one or more chats fail.
`DOWNLOAD` is set by `chats update` from the Telegram folder. `SUMMARY` is set only by `chats set`.

### `tgcs threads`

```bash
# List threads (newest day by default)
tgcs threads ls --chat CHAT
tgcs threads ls --chat CHAT --date YYYY-MM-DD
tgcs threads ls --chat CHAT --from YYYY-MM-DD --to YYYY-MM-DD
tgcs threads ls --chat CHAT --days N
tgcs threads ls --chat CHAT --days 3 --min-msgs 10 # filter (default: 4)
tgcs threads ls --chat CHAT --sort count # sort by msg count

# Show all messages in a thread (spans date boundaries)
tgcs threads show --chat CHAT ROOT_ID
```

Output of `threads ls`:
```
DATE        MESSAGES  ROOT_ID  URL
2025-05-22        42   629942  https://t.me/example_group/629942/
2025-05-22        28   629800  https://t.me/example_group/629800/
```

Output of `threads show`:
```
[629942] user123: Here is the first message text
[629943] other_user: Reply text here
```

### Read messages and summaries

```bash
tgcs messages --chat CHAT # newest day, JSONL
tgcs messages --chat CHAT --days 7 --format md # last 7 days, one line per message
tgcs messages --chat CHAT --from YYYY-MM-DD --to YYYY-MM-DD
tgcs messages --chat CHAT --grep "keyword" # search all days (case-insensitive)
tgcs messages --chat CHAT --grep "keyword" --days 30 # search the last 30 days
tgcs summaries --chat CHAT # newest saved summary
tgcs summaries --chat CHAT --days 7
```

`--date`, `--from/--to` and `--days` are mutually exclusive. Days are UTC dates.

### Files, backup, schema

```bash
tgcs export --out DIR # all chats
tgcs export --out DIR --chat CHAT --from YYYY-MM-DD --to YYYY-MM-DD
tgcs export --out DIR --chat CHAT --split none # one history.jsonl
tgcs export --out DIR --chat CHAT --threads 4 # also threads with 4+ messages
tgcs backup FILE.db # consistent copy of the database
tgcs schema # SQL schema
tgcs migrate # one time: copy 0.0.x chat folders into the database
```

Export writes `{name}-{peer}/history/{YYYY-MM-DD}.jsonl`, `summaries/{YYYY-MM-DD}.md` and `threads/{YYYY-MM-DD}-{root_id}.jsonl`. tgcs never reads these files back, so a changed export file changes nothing.

---

## Data

Base: `~/.local/share/tgcs/` - change it with `data_dir` in the config.

```
tgcs.db # all chat data (SQLite, WAL mode)
user.session # Telegram user session
bot.session # Telegram bot session (notifications)
```

Per-chat LLM rules: `~/.config/tgcs/chats/{peer}.md` (`chats update` makes an empty file).

Do not open `tgcs.db` for writing. Use the commands above.

### Tables

- `chats` - one row per chat. `peer` (key), `kind` (user/chat/channel), `tg_id`, `access_hash`, `title`, `username`, `link_prefix` (base of message links), `downloading_enabled`, `summarization_enabled`
- `messages` - key (`peer`, `id`). `date` (ISO, UTC; the day is `substr(date, 1, 10)`), `from_id` (stable sender id), `from_username` (can be empty or change), `reply_to`, `text`, `data` (full message JSON)
- `day_summaries` - only after the first summary. Key (`peer`, `day`). `summary`, `notified_at`

### Message format (`data` column, `tgcs messages`, export files)

Field names mostly follow the [Telegram Desktop export
format](https://core.telegram.org/import-export).

```json
{"id": 629918, "type": "message", "date": "2025-05-22T02:39:52+00:00",
 "from_username": "user_a", "from_id": "user100000000", "text": "Text here",
 "reply_to_message_id": 629899, "reactions": {"👍": 3}}
```

---

## Answering questions about chat content

Data is usually **already downloaded**. Answer from the local data, not by running `chats download` (slow, and Telegram can limit requests).

**1. Check freshness first.** `tgcs chats ls` shows a `LAST MESSAGE` column per chat:

```
PEER               USERNAME       DOWNLOAD  SUMMARY  LAST MESSAGE      MESSAGES  TITLE
channel1234567890  example_group  true      true     2026-05-29 22:45     12345  Example group
```

If `LAST MESSAGE` for the target chat is **not today**, the local data is stale. Tell the user to download first and stop:

```bash
tgcs chats download CHAT --days N # N = days back to cover the question
```

**2. If fresh, read the data:**

```bash
tgcs messages --chat CHAT --grep "keyword" --format md # keyword search
tgcs messages --chat CHAT --days 1 --format md # what happened today
tgcs messages --chat CHAT --days 7 | jq -r 'select(.from_username == "username") | .text'
tgcs threads ls --chat CHAT --days 7 --sort count # most active threads
```

Count messages per day: `tgcs messages --chat CHAT --days 30 | jq -r '.date[:10]' | sort | uniq -c`.

---

## Summarization

Optional. For setup, config, commands, and how to present summaries to the user, read [references/summarization.md](references/summarization.md).

---

## Installing this skill in other agents

```bash
npx skills add akinolur/tgcs -s tgcs-guide # pick agents interactively
npx skills add akinolur/tgcs -s tgcs-guide -a claude -y # one agent
hermes skills install akinolur/tgcs/skills/tgcs-guide # Hermes
npx skills add akinolur/tgcs -s tgcs-guide -a universal -g -y # ~/.config/agents/skills
ln -s ~/.config/agents/skills/tgcs-guide ~/.nanobot/workspace/skills/tgcs-guide # nanobot
```

Refresh with `npx skills update`.
