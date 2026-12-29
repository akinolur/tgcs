# tgcs (telegram chats summary)

CLI to download the history of Telegram groups and private chats to a local SQLite database.
Use it as a data source for an AI agent, or to get a daily digest.

## Features

- Incremental download of messages and reactions
- Messages grouped into threads by reply chains
- One SQLite file, read with CLI commands or exported as JSONL and Markdown
- QR-code login, no phone number required
- Optional LLM summaries, sent to you by a Telegram bot

## Security note

tgcs uses a Telegram user session. The session gives full access to your account until you revoke it. Keep `~/.local/share/tgcs/*.session` private. To uninstall, delete the session files and revoke the session in Telegram > Settings > Devices.

Telegram can limit requests ([`FLOOD_WAIT`](https://core.telegram.org/api/errors#420-flood)) and can [ban](https://core.telegram.org/api/obtaining_api_id#using-the-api-id) accounts that abuse the API. Obey the [API Terms of Service](https://core.telegram.org/api/terms).

## Install

```bash
git clone https://github.com/akinolur/tgcs.git && cd tgcs
uv tool install --editable .
```

## Quick start

Get your `api_id` and `api_hash`: [instructions](https://core.telegram.org/api/obtaining_api_id).

```bash
tgcs init                            # create ~/.config/tgcs/config.toml
# set api_id and api_hash in the config
tgcs auth login                      # scan the QR code
# in Telegram, put the chats into the folder "tgcs"
tgcs chats update                    # find chats in the folder
tgcs chats download --all --days 30  # download the last 30 days
tgcs chats ls                        # show chats and their peer keys
tgcs threads ls --chat CHAT          # show threads
```

`CHAT` is a peer key (`channel123`, `chat123`, `user123`), `@username` or the exact title.
Data is in `~/.local/share/tgcs/tgcs.db`. Add `--help` to any command.

## Read the data

```bash
tgcs messages --chat CHAT --days 3 --format md    # messages of the last 3 days
tgcs messages --chat CHAT --grep python           # search all days
tgcs summaries --chat CHAT --days 7               # saved summaries
tgcs export --out ~/tgcs-export --chat CHAT       # JSONL and Markdown files
tgcs backup ~/tgcs-backup.db                      # copy of the database
```

Export goes in one direction: tgcs does not read the exported files.
Do not keep the data dir on a network file system: SQLite is not safe there.

## Upgrade from 0.0.x

Version 0.1.0 keeps the data in SQLite, not in chat folders. Run `tgcs migrate` once. It copies all chats into `tgcs.db` and does not change the old folders. Remove them when you are sure. `additional_requirements.md` moves to `~/.config/tgcs/chats/{peer}.md`. The `layout` setting, `chats layout` and `threads dump` are removed: use `tgcs export`.

## Usage ideas

- Run `tgcs chats update && tgcs chats download --all --days 7` every day with cron
- Give the data to a personal agent (Hermes, nanobot) with the tgcs-guide skill. Ask it about your chats
- Let your agent make its own periodic summaries from the threads

## Agent skill

The skill `skills/tgcs-guide` tells an agent how to set up and use tgcs, and how to read its data. For all other setup details, ask your agent.

```bash
npx skills add akinolur/tgcs -s tgcs-guide              # Claude Code, Codex, and others
hermes skills install akinolur/tgcs/skills/tgcs-guide   # Hermes
```

## Summaries

tgcs can make a daily summary of each group: an LLM gives a name to each thread, and a Telegram bot sends you the result. This part is optional and needs extra dependencies:

```bash
uv tool install --editable ".[summary]"
```

Then set the `[llm]` and `[telegram_bot]` sections in the config and run:

```bash
tgcs summarize --all --tg --days 7
```

Extra rules for the LLM go to `~/.config/tgcs/chats/{peer}.md`. To leave a chat out of `tgcs summarize --all`, run `tgcs chats set CHAT --no-summary`. `tgcs summarize --chat CHAT` still processes it.

Any OpenAI-compatible API works. The Groq free tier is enough for daily summaries.

Daily cron example:

```
0 9 * * * (tgcs chats update && tgcs chats download --all --days 7 && tgcs summarize --all --tg --days 7) 2>&1 | logger -t tgcs
```
