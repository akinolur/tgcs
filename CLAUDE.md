## Project Overview

Telegram chat history downloader and summarizer

## General rules

- respect XDG specification
- write concrete default values to the config during `tgcs init`, such as `# group_folder = "tgcs"`, instead of empty placeholders
- at the CLI layer, load only the dependencies required by the selected command; load optional dependencies lazily and only after validation
- prefer focused, compact solutions with a small blast radius

## Architecture

Project features can be divided into 2 groups:
- core: cli, telegram integration, work with history
- summarization
These groups must be strictly divided and almost independent. User must be able to install core dependencies without summarization dependencies and use core cli commands.

**Storage**: all chat data is in one SQLite file, `{data_dir}/tgcs.db`. `tgcs/store.py`
has the schema and every query (`Store`). `FilePathManager` (`paths.py`) gives the paths
of the database, sessions, prompts and per-chat config files. Do not add chat data files.

```
{data_dir}/
  tgcs.db        # chats, messages, day_summaries
  user.session
  bot.session
~/.config/tgcs/
  chats/{peer}.md  # per-chat LLM rules, user-owned
```

- A chat key is the peer: `user123`, `chat123` or `channel123`. Titles are not unique.
  `--chat` takes the peer, `@username` or the exact title (`resolve_chat` in `commands/_common.py`).
- `messages` key is (`peer`, `id`). A download upserts in one transaction, so edits and
  late messages are kept and a crash writes nothing.
- `messages.date` is UTC ISO; the day is `substr(date, 1, 10)` (indexed).
- A day is complete when the chat has a message on a later day. Only complete days are
  summarized. A day with a summary is never summarized again.
- `day_summaries` (summary, `notified_at`) is created by the first `save_summary`, so a
  database without summarize has only `chats` and `messages`.
- Schema changes: append a step to `SCHEMA_STEPS`. `PRAGMA user_version` counts the steps.
  Never edit a released step.
- Flags, both default true: `downloading_enabled` (set by `chats update` from Telegram folder
  membership) and `summarization_enabled` (user-owned, set only by `chats set`).
- `tgcs migrate` (`migrate.py`) copies 0.0.x chat folders into the database and never
  changes them. It is for one or two users and one run: it stops on the first error.
  `tgcs export` writes files that tgcs never reads back.

## Workflow System

**Summarization workflow parts:**
Workflow Execution: A configurable pipeline (`workflows/`) processes the messages of each day:
   - `PrepareThreadsStep`: Organizes messages into threads based on reply chains
   - `GenerateThreadsNameStep`: Uses an LLM to generate descriptive names for each thread
   - `RepairJsonStep`: Ensures JSON output from the LLM is valid
   - `PostProcessStep`: Formats the final summary using a Mustache template (`~/.config/tgcs/summary.mustache`)

With `--tg`, `summarize` sends the saved summaries after the workflow (`Notificator.notify`).

Each step in `workflows/` implements the `Step` interface with a `process` method that transforms the data. When modifying the project, consider whether your changes fit into an existing workflow step or if a new step is needed.

## Testing approach
- for end-to-end tests, use a fake container with fake dependencies
- most unit tests need only fake dependencies, not a fake container
- avoid monkeypatching
