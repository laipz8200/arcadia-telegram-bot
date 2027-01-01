import logging
import os

import httpx
from telegram.ext import Application

from adapters.bilibili import BilibiliResolver
from adapters.telegram import ALLOWED_UPDATES, TelegramAdapter
from adapters.x import XResolver
from application import CleanLinks

logger = logging.getLogger(__name__)


def _get_bot_token() -> str:
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    if not token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is not set")
    return token


def register_handlers(application: Application, client: httpx.AsyncClient) -> None:
    clean_links = CleanLinks([BilibiliResolver(client), XResolver()])
    TelegramAdapter(clean_links).register_handlers(application)


def run_bot() -> None:
    token = _get_bot_token()
    client = httpx.AsyncClient(limits=httpx.Limits(max_connections=8))

    async def close_client(_: Application) -> None:
        await client.aclose()

    application = Application.builder().token(token).post_shutdown(close_client).build()
    register_handlers(application, client)
    logger.info("Starting bot polling")
    application.run_polling(allowed_updates=ALLOWED_UPDATES)


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    # HTTPX logs full request URLs, including short codes and bot tokens, at INFO.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    run_bot()


if __name__ == "__main__":
    main()
