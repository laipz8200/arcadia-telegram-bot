import logging
import os

import httpx
from telegram import BusinessConnection, Chat, Message, Update
from telegram.error import BadRequest, Forbidden
from telegram.ext import (
    Application,
    BusinessConnectionHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from adapters.bilibili import BilibiliResolver
from adapters.x import XResolver
from application import CleanLinks
from domain import Edit, MessageLinks, Reply, Scope
from replace_links import iter_link_replies, message_links, replace_links_in_text

logger = logging.getLogger(__name__)


def _editable_owner(connection: BusinessConnection) -> int | None:
    if connection.is_enabled and connection.rights and connection.rights.can_reply:
        return connection.user.id
    return None


async def handle_business_connection(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    if connection := update.business_connection:
        owners = context.bot_data.setdefault("business_owners", {})
        owners[connection.id] = _editable_owner(connection)


async def _can_edit_private_message(
    message: Message, context: ContextTypes.DEFAULT_TYPE
) -> bool:
    connection_id = message.business_connection_id
    if (
        message.chat.type != Chat.PRIVATE
        or not connection_id
        or message.from_user is None
        or message.sender_business_bot is not None
    ):
        return False

    owners = context.bot_data.setdefault("business_owners", {})
    if connection_id not in owners:
        # The account may have connected before this polling session started.
        connection = await context.bot.get_business_connection(connection_id)
        owners[connection_id] = _editable_owner(connection)
    return message.from_user.id == owners[connection_id]


async def handle_group_message(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    message = update.message
    if message is None:
        return
    # Anonymous group admins can appear as a bot acting on behalf of the chat.
    bot_only = bool(
        message.from_user and message.from_user.is_bot and not message.sender_chat
    )
    request = MessageLinks(
        Scope.GROUP, tuple(message_links(message).values()), bot_only=bot_only
    )
    plan = await context.bot_data["clean_links"].execute(request)
    if not isinstance(plan, Reply):
        return
    try:
        for reply in iter_link_replies(plan.ordered_targets):
            await message.reply_text(reply, do_quote=True)
    except (BadRequest, Forbidden) as error:
        logger.warning("Telegram rejected a group reply: %s", error)


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    if message is None or not (text := message.text or message.caption):
        return

    links = message_links(message)
    if not links:
        return

    try:
        channel = update.channel_post is not None
        request = MessageLinks(
            Scope.CHANNEL if channel else Scope.PRIVATE,
            tuple(links.values()),
            authorized_owner=not channel
            and await _can_edit_private_message(message, context),
        )
        plan = await context.bot_data["clean_links"].execute(request)
        if not isinstance(plan, Edit):
            return
        entities = message.entities if message.text else message.caption_entities
        updated_text, updated_entities = replace_links_in_text(
            text, entities, links, plan.replacements
        )
        if message.text:
            await message.edit_text(updated_text, entities=updated_entities)
        else:
            await message.edit_caption(updated_text, caption_entities=updated_entities)
    except (BadRequest, Forbidden) as error:
        if update.channel_post is not None:
            raise
        # Telegram also enforces a per-chat window for business edits.
        logger.warning("Telegram rejected a private chat edit: %s", error)


def _get_bot_token() -> str:
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    if not token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is not set")
    return token


def register_handlers(application: Application, client: httpx.AsyncClient) -> None:
    application.bot_data["clean_links"] = CleanLinks(
        (BilibiliResolver(client), XResolver())
    )
    application.add_handler(BusinessConnectionHandler(handle_business_connection))
    application.add_handler(
        MessageHandler(
            filters.UpdateType.MESSAGE & filters.ChatType.GROUPS,
            handle_group_message,
        )
    )
    application.add_handler(
        MessageHandler(
            filters.UpdateType.CHANNEL_POST | filters.UpdateType.BUSINESS_MESSAGES,
            handle_message,
        )
    )


def run_bot() -> None:
    token = _get_bot_token()
    client = httpx.AsyncClient(limits=httpx.Limits(max_connections=8))

    async def close_client(_: Application) -> None:
        await client.aclose()

    application = Application.builder().token(token).post_shutdown(close_client).build()
    register_handlers(application, client)
    logger.info("Starting bot polling")
    application.run_polling(
        allowed_updates=[
            Update.MESSAGE,
            Update.CHANNEL_POST,
            Update.BUSINESS_CONNECTION,
            Update.BUSINESS_MESSAGE,
            Update.EDITED_BUSINESS_MESSAGE,
        ]
    )


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    # HTTPX logs full request URLs, including short codes and bot tokens, at INFO.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    run_bot()


if __name__ == "__main__":
    main()
