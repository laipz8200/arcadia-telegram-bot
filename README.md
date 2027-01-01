# Arcadia Telegram Bot

## What it does

The bot replaces `x.com` links with `fixupx.com` in new channel posts and in
messages you send or edit in private chats connected through **Chat Automation**.
It edits visible URLs and links behind text in both messages and media captions.

The bot leaves links without a path unchanged, including `x.com`,
`https://x.com/`, and `https://x.com/?s=20`.

When a link has a path, the bot removes all query parameters and keeps the
fragment. For example, `https://x.com/user/status/123?s=20#details` becomes
`https://fixupx.com/user/status/123#details`.

## Private chats

In Telegram, open **Settings → Chat Automation**, choose this bot, include the
chats you want, and allow replies. An existing connection works after a restart
without reconnecting or adding an account ID to the environment.

The bot only edits your outgoing messages. It ignores messages from contacts
and direct messages to the bot. If Telegram rejects an edit, the original
message stays in place and the bot sends no reply.

[Telegram's reply permission](https://core.telegram.org/bots/api#businessbotrights)
requires an incoming message in that chat within the last 24 hours.
[Telegram also limits edits](https://core.telegram.org/bots/api#editmessagetext)
to 48 hours after sending for messages you wrote without an inline keyboard.

## Setup (uv)

- Create and sync the environment:

```bash
uv sync
```

- Install dev dependencies:

```bash
uv sync --group dev
```

## Run the bot

```bash
uv run python main.py
```

Ensure `TELEGRAM_BOT_TOKEN` is set in your environment.

## Tests

```bash
uv run --group dev pytest
```
