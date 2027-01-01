"""Single-line operational logs for the bot and its adapters."""

import logging
import time
import traceback
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

_update_id = ContextVar[int | None]("update_id", default=None)


@contextmanager
def log_update(update_id: int) -> Iterator[None]:
    """Child tasks inherit the ID, including concurrent short-link lookups."""
    token = _update_id.set(update_id)
    try:
        yield
    finally:
        _update_id.reset(token)


def event(name: str, **fields: str | int | float) -> dict:
    """Attach fixed labels and measurements to a standard logging record."""
    return {"event": name, "update_id": _update_id.get(), "fields": fields}


def error_fields(error: BaseException) -> dict[str, str]:
    """Keep the failure location without printing exception text or locals."""
    fields = {"error": type(error).__name__}
    if error.__cause__:
        fields["cause"] = type(error.__cause__).__name__
    if error.__traceback__:
        frame = traceback.extract_tb(error.__traceback__, limit=-1)[0]
        fields["source"] = f"{Path(frame.filename).name}:{frame.lineno}"
    return fields


class BotFormatter(logging.Formatter):
    converter = time.gmtime

    def format(self, record: logging.LogRecord) -> str:
        timestamp = self.formatTime(record, "%Y-%m-%dT%H:%M:%S")
        prefix = f"{timestamp}.{record.msecs:03.0f}Z {record.levelname} {record.name}"
        data = vars(record)
        bot_logger = record.name == "main" or record.name.startswith("adapters.")
        if not bot_logger or "event" not in data:
            # Dependency messages and tracebacks can contain tokens or whole updates.
            detail = f"source={record.funcName}:{record.lineno}"
            if record.exc_info:
                detail += f" error={type(record.exc_info[1]).__name__}"
            return f"{prefix} event=dependency {detail}"

        parts = [prefix, record.getMessage(), f"event={data['event']}"]
        if data.get("update_id") is not None:
            parts.append(f"update_id={data['update_id']}")
        parts.extend(f"{key}={value}" for key, value in data["fields"].items())
        return " ".join(parts)


def configure_logging(level: str) -> None:
    level = level.strip().upper()
    if level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
        raise SystemExit("LOG_LEVEL must be DEBUG, INFO, WARNING, ERROR or CRITICAL")

    handler = logging.StreamHandler()
    handler.setFormatter(BotFormatter())
    handler.setLevel(level)
    # Only the bot opts into verbose logs. HTTPX and Telegram log URLs and updates.
    logging.basicConfig(level=logging.WARNING, handlers=[handler], force=True)
    logging.getLogger("adapters").setLevel(level)
    logging.getLogger("main").setLevel(level)
