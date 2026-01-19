# Arcadia Telegram Bot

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
