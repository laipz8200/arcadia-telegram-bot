<div align="center">

# Arcadia Telegram Bot

Turn `x.com` links into `fixupx.com` links without tracking parameters.

<p><img src="docs/group-reply.svg" width="560" alt="In a group, you share x.com/telegram?s=20. Arcadia replies with fixupx.com/telegram and leaves your message intact."></p>

**[<img src="docs/icons/telegram.svg" width="18" height="18" align="absmiddle" alt=""> Follow @ningxueye on Telegram](https://t.me/ningxueye)**

</div>

| Chat | What Arcadia does |
| --- | --- |
| [<img src="docs/icons/groups.svg" width="18" height="18" align="absmiddle" alt=""> Groups and supergroups](#groups-and-supergroups) | Replies with clean links and leaves the original intact. |
| [<img src="docs/icons/channel.svg" width="18" height="18" align="absmiddle" alt=""> Channels](#channels) | Edits new posts in place. |
| [<img src="docs/icons/private.svg" width="18" height="18" align="absmiddle" alt=""> Private chats](#private-chats) | Edits your outgoing messages in connected chats. |

Arcadia handles visible URLs and links behind text in messages and media captions. It removes the entire query string and keeps fragments like `#details`. Links without a path, such as `x.com` and `https://x.com/?s=20`, stay unchanged.

## Quick start

You'll need [uv](https://docs.astral.sh/uv/getting-started/installation/) and Python 3.13 or later.

1. Send `/newbot` to [@BotFather](https://t.me/BotFather) to create a bot.
2. Set the `TELEGRAM_BOT_TOKEN` environment variable to the token you receive. Keep it private.
3. Start Arcadia from the repository root and leave it running.

```bash
uv sync
uv run python main.py
```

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
