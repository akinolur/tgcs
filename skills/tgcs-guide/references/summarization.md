# Summarization

Optional. Needs extra dependencies: `uv tool install --editable ".[summary]"`.
Works for chats with `SUMMARY` true in `tgcs chats ls` (change it with `tgcs chats set CHAT --summary/--no-summary`).
A day gets a summary when the chat has a message on a later day. After a quiet period, the last day waits for the next message. Each day gets one summary; later messages do not change it.

Config:
```toml
[settings]
summary_template = "~/.config/tgcs/summary.mustache"

[telegram_bot]
bot_token = "123456:ABC-DEF..." # bot token for notifications
tg_users = ["123456789"] # user IDs to send summaries to

[llm]
api_key = "gsk_..."
model = "llama-3.3-70b-versatile"
url = "https://api.groq.com/openai/v1" # any OpenAI-compatible endpoint
```

Prompt: `~/.config/tgcs/prompts/summary.toml` (created by `tgcs init`).
Extra rules per chat: `~/.config/tgcs/chats/{peer}.md`.

```bash
tgcs summarize --all # summarize all enabled chats
tgcs summarize --all --tg # + send Telegram notifications
tgcs summarize --chat CHAT # single chat
tgcs summarize --all --days 3 # last 3 days only
tgcs summarize preview # render template with sample data
tgcs notification --all # send saved summaries
tgcs notification --chat CHAT --days 3
```

Daily cron with summaries:
```
0 9 * * * (tgcs chats update && tgcs chats download --all --days 7 && tgcs summarize --all --tg --days 7) 2>&1 | logger -t tgcs
```

## Summary template

`~/.config/tgcs/summary.mustache` (created by `tgcs init`). Edit it, then run `tgcs summarize preview`.

Variables:
- `{{group_name}}` - chat name
- `{{date}}` - date in `YYYY-MM-DD` format
- `{{#threads}}` / `{{/threads}}` - loop over threads
  - `{{name}}` - thread name (from LLM)
  - `{{count}}` - message count
  - `{{url}}` - deep link to the thread

## Presenting thread summaries

When showing thread data to the user (from `threads ls`, `tgcs summaries`, or any other source), always format it as markdown in the default template style:

```
#group_name
Date: YYYY-MM-DD

- Thread name ([N](https://t.me/group/ROOT_ID/))
- Another thread ([M](https://t.me/group/ROOT_ID2/))
```

- **Thread name**: use the name from `tgcs summaries --chat CHAT --date YYYY-MM-DD`. If there is no summary, ask the user to run `tgcs summarize --chat CHAT` first.
- **N**: message count (MESSAGES column from `threads ls`).
- **Link**: URL from `threads ls`, points to the first message in the thread.
- For multiple dates: repeat the header block for each date.
