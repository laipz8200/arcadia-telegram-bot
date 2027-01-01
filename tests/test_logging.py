import asyncio
import logging
import re
from unittest.mock import patch

import pytest
from telegram.error import InvalidToken

import main
from bot_logging import configure_logging, event, log_update


@pytest.fixture
def isolated_logging(monkeypatch):
    # Exercise the real stderr handler without replacing pytest's own handlers.
    root = logging.getLogger()
    monkeypatch.setattr(root, "handlers", [])
    levels = {
        logging.getLogger(name): logging.getLogger(name).level
        for name in ("", "main", "adapters")
    }
    yield
    for logger, level in levels.items():
        logger.setLevel(level)
    for handler in root.handlers:
        handler.close()


def test_debug_output_excludes_request_and_exception_data(isolated_logging, capsys):
    configure_logging("debug")
    with log_update(0):
        logging.getLogger("adapters.telegram").debug(
            "Skipped message", extra=event("skipped", reason="no_links")
        )
    for name in ("httpx", "httpcore", "telegram.ext.Application"):
        logging.getLogger(name).info("https://private.example/secret")
        logging.getLogger(name).debug("private message")
    try:
        raise InvalidToken("secret")
    except InvalidToken:
        logging.getLogger("telegram").exception(
            "private message",
            extra={"event": "private event", "fields": {"details": "secret"}},
        )

    message, dependency = capsys.readouterr().err.splitlines()
    assert re.fullmatch(
        r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z DEBUG adapters\.telegram "
        r"Skipped message event=skipped update_id=0 reason=no_links",
        message,
    )
    assert "event=dependency" in dependency
    assert "error=InvalidToken" in dependency
    assert "secret" not in dependency
    assert "private" not in dependency
    assert "update_id" not in dependency


def test_default_level_and_polling_lifecycle(isolated_logging, monkeypatch, capsys):
    monkeypatch.delenv("LOG_LEVEL", raising=False)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "fake-token")
    with (
        patch.object(main.Application, "run_polling") as poll,
        patch("main.httpx.AsyncClient"),
    ):
        main.main()
        poll.assert_called_once_with(allowed_updates=main.ALLOWED_UPDATES)
    logging.getLogger("adapters.telegram").debug("Skipped", extra=event("skipped"))
    start, stop = capsys.readouterr().err.splitlines()
    assert "event=polling_starting" in start
    assert "event=polling_stopped" in stop


def test_startup_failure_never_prints_the_token(isolated_logging, monkeypatch, capsys):
    monkeypatch.setenv("LOG_LEVEL", "error")
    with patch("main.run_bot", side_effect=InvalidToken("rejected secret")):
        with pytest.raises(SystemExit) as caught:
            main.main()
    assert caught.value.code == 1
    output = capsys.readouterr().err
    assert "event=bot_failed" in output
    assert "error=InvalidToken" in output
    assert "secret" not in output
    assert "Traceback" not in output


def test_invalid_level_is_rejected():
    with pytest.raises(SystemExit, match="LOG_LEVEL"):
        configure_logging("verbose")


def test_concurrent_updates_restore_the_previous_context():
    async def observe(update_id):
        with log_update(update_id):
            await asyncio.sleep(0)
            return event("lookup")["update_id"]

    async def check():
        with log_update(7):
            assert await asyncio.gather(observe(10), observe(20)) == [10, 20]
            assert event("delivery")["update_id"] == 7
        assert event("polling_stopped")["update_id"] is None

    asyncio.run(check())
