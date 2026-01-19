import logging
import os

from telegram import Update
from replace_links import replace_x_links_in_text
from telegram.ext import Application, ContextTypes, MessageHandler, filters

logger = logging.getLogger(__name__)


async def handle_channel_post(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    del context
    message = update.channel_post
    if message is None:
        return

    if message.text:
        updated_text, updated_entities, changed = replace_x_links_in_text(
            message.text, message.entities
        )
        if changed:
            await message.edit_text(updated_text, entities=updated_entities)
        return

    if message.caption:
        updated_caption, updated_entities, changed = replace_x_links_in_text(
            message.caption, message.caption_entities
        )
        if changed:
            await message.edit_caption(
                updated_caption, caption_entities=updated_entities
            )


def _get_bot_token() -> str:
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    if not token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is not set")
    return token


def run_bot() -> None:
    application = Application.builder().token(_get_bot_token()).build()
    application.add_handler(
        MessageHandler(filters.UpdateType.CHANNEL_POST, handle_channel_post)
    )

    logger.info("Starting bot polling")
    application.run_polling()


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    run_bot()


if __name__ == "__main__":
    main()
