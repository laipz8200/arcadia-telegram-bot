<div align="center">

# Arcadia Telegram Bot

Clean X and Bilibili links and expand `b23.tv` video links.

<p><img src="docs/group-reply.svg" width="560" alt="In a group, you share x.com/telegram?s=20. Arcadia replies with fixupx.com/telegram and leaves your message intact."></p>

[![Follow @ningxueye on Telegram](docs/telegram-badge.svg)](https://t.me/ningxueye)

</div>

| Chat | What Arcadia does |
| --- | --- |
| [Groups and supergroups](#groups-and-supergroups) | Replies with clean links and leaves the original intact. |
| [Channels](#channels) | Edits new posts in place. |
| [Private chats](#private-chats) | Edits your outgoing messages in connected chats. |

Arcadia handles visible URLs and links behind text in messages and media captions.

- **X** — Arcadia replaces `x.com` with `fixupx.com`, removes the query string and keeps fragments like `#details`. Links without a path stay unchanged.
- **Bilibili** — Arcadia converts `b23.tv` and Bilibili video links to `https://www.bilibili.com/video/…`. It keeps the AV or BV ID and the part number (`p`), and removes other parameters and fragments. For example, `b23.tv/BV1GJ411x7h7?p=2&share_source=copy` becomes `https://www.bilibili.com/video/BV1GJ411x7h7?p=2`.

Arcadia reads AV and BV IDs locally. For other short codes it sends a `HEAD` request to `b23.tv` without the query string and reads the redirect without loading the video page. A part number on the shared link takes precedence over the redirect's part number. Arcadia caches successful lookups in memory for up to an hour and leaves unresolved and non-video links unchanged.

## Quick start

Send `/newbot` to [@BotFather](https://t.me/BotFather) to create a bot. Keep the token private and **choose one setup per token**.

Install Git and [uv](https://docs.astral.sh/uv/getting-started/installation/) on the machine that will run the bot. uv can [download Python 3.13](https://docs.astral.sh/uv/guides/install-python/) for the bot automatically.

Clone the repository where you'll run the commands below. For installation over SSH, that's your computer.

```bash
git clone https://github.com/laipz8200/arcadia-telegram-bot.git ~/arcadia-telegram-bot
cd ~/arcadia-telegram-bot
```

### Linux server with automatic updates

The server needs systemd, tar and Python 3.11+ for the launcher. Stop any manually started copy of the bot before installing. The SSH installer creates `~/arcadia-telegram-bot` on the server if it's missing and reuses an existing clone.

| Where to run the installer | Command |
| --- | --- |
| On the server, from `~/arcadia-telegram-bot` | `bash deploy/install.sh` |
| On your computer, from a local checkout | `bash deploy/install.sh my-server` (replace `my-server` with your SSH alias) |

Enter your token at the hidden prompt. After installation, you can disconnect. The `arcadia-telegram-bot` user service starts at boot and checks `main` for updates about once a minute. See the [deployment guide](deploy/README.md) for logs and service commands.

### Run locally

Set the `TELEGRAM_BOT_TOKEN` environment variable in your shell, then run the bot from the repository root.

```bash
uv run --locked --no-dev python -m main
```

Keep the terminal open while the bot runs. Press **Ctrl+C** to stop it.

## Connect a chat

### Groups and supergroups

To let the bot read ordinary group messages, send `/setprivacy` to [@BotFather](https://t.me/BotFather), choose your bot, and select **Disable**. You can skip this step if the bot is a group administrator.

Add the bot to the group and allow it to send messages. If you changed the privacy setting after adding the bot, [remove it and add it back](#troubleshooting).

Arcadia lists each distinct link once, in the order it appears. Replies stay in the same forum topic. Editing an existing group message doesn't trigger a reply.

### Channels

Add the bot as a channel administrator with [Edit Messages](https://core.telegram.org/bots/api#chatadministratorrights) permission. Arcadia edits new posts and their captions directly.

### Private chats

Open **Settings → Chat Automation** in Telegram. Choose your bot, select the chats to include, and allow replies. Arcadia reconnects after a restart without needing your account ID.

Arcadia updates messages you send or edit. It ignores incoming messages and direct messages to the bot. If Telegram rejects an edit, Arcadia leaves the original intact and sends no reply.

Telegram requires an [incoming message in the last 24 hours](https://core.telegram.org/bots/api#businessbotrights). For messages you send without an inline keyboard, Telegram also limits [edits to the first 48 hours](https://core.telegram.org/bots/api#editmessagetext).

## Troubleshooting

### The bot only replies when addressed directly in a group

Try `/test@YourBot https://x.com/telegram` with your bot's username in place of `YourBot`. If that works but the link alone gets no reply, the group may still be using the previous [privacy setting](https://core.telegram.org/bots/features#privacy-mode).

1. Send `/setprivacy` to [@BotFather](https://t.me/BotFather). Select your bot and confirm **Group Privacy Mode** is disabled.
2. **Remove the bot from the affected group and add it back.** Telegram applies the new setting when the bot rejoins. Check that it can send messages.
3. From your personal account, send `https://x.com/telegram` as a **new message** without a command or mention. The bot should reply with `https://fixupx.com/telegram`.

You can keep the bot as a regular group member. No server restart is needed.

## Development

```bash
uv sync --group dev
uv run pytest
uv run ruff check .
uv run ruff format --check .
```
