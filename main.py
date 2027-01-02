import logging
import os

import httpx
from telegram.ext import Application

from adapters.bilibili import BilibiliResolver
from adapters.telegram import ALLOWED_UPDATES, TelegramAdapter
from adapters.tiktok import TikTokResolver
from adapters.x import XResolver
from application import CleanLinks
from bot_logging import configure_logging, error_fields, event

logger = logging.getLogger("main")


def _get_bot_token() -> str:
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    if not token:
        raise SystemExit("TELEGRAM_BOT_TOKEN is not set")
    return token


def register_handlers(application: Application, client: httpx.AsyncClient) -> None:
    clean_links = CleanLinks([BilibiliResolver(client), XResolver(), TikTokResolver()])
    TelegramAdapter(clean_links).register_handlers(application)


def run_bot() -> None:
    token = _get_bot_token()
    client = httpx.AsyncClient(limits=httpx.Limits(max_connections=8))

    async def close_client(_: Application) -> None:
        await client.aclose()

    application = Application.builder().token(token).post_shutdown(close_client).build()
    register_handlers(application, client)
    logger.info("Starting bot polling", extra=event("polling_starting"))
    application.run_polling(allowed_updates=ALLOWED_UPDATES)
    logger.info("Bot polling stopped", extra=event("polling_stopped"))


def main() -> None:
    configure_logging(os.getenv("LOG_LEVEL", "INFO"))
    try:
        run_bot()
    except Exception as error:
        # Telegram includes the rejected token in the startup exception.
        logger.critical("Bot exited", extra=event("bot_failed", **error_fields(error)))
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
