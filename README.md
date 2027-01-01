# Arcadia Telegram Bot

## What it does

The bot converts `x.com` links to `fixupx.com`. It recognizes visible URLs and
links behind text in messages and media captions.

- In groups and supergroups, it replies with the corrected links and leaves
  the original message unchanged.
- In channels, it edits new posts directly.
- In private chats connected through **Chat Automation**, it updates your
  outgoing messages when you send or edit them.

The bot leaves links without a path unchanged, including `x.com`,
`https://x.com/`, and `https://x.com/?s=20`.

When a link has a path, the bot removes all query parameters and keeps the
fragment. For example, `https://x.com/user/status/123?s=20#details` becomes
`https://fixupx.com/user/status/123#details`.

## Groups and supergroups

Add the bot to the group and allow it to send messages. To let it read ordinary
group messages, make it a group administrator or use `/setprivacy` in
[@BotFather](https://t.me/BotFather) to disable
[Group Privacy Mode](https://core.telegram.org/bots/features#privacy-mode).
If you change the privacy setting, remove and re-add the bot for it to take effect.

The bot replies to each new message that contains eligible X links, listing each
distinct corrected link once in the order it appears. Replies stay in the same
forum topic. Editing a message does not trigger another reply.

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
