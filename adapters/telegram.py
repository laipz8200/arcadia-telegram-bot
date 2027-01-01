import logging
from collections.abc import Iterable, Iterator, Mapping, Sequence

from telegram import Bot, BusinessConnection, Chat, Message, MessageEntity, Update
from telegram.constants import MessageLimit
from telegram.error import BadRequest, Forbidden
from telegram.ext import (
    Application,
    BusinessConnectionHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from application import CleanLinks
from domain import DeliveryPlan, Edit, MessageLinks, Reply, Scope

logger = logging.getLogger(__name__)

ALLOWED_UPDATES = (
    Update.MESSAGE,
    Update.CHANNEL_POST,
    Update.BUSINESS_CONNECTION,
    Update.BUSINESS_MESSAGE,
    Update.EDITED_BUSINESS_MESSAGE,
)


def _editable_owner(connection: BusinessConnection) -> int | None:
    if connection.is_enabled and connection.rights and connection.rights.can_reply:
        return connection.user.id
    return None


class TelegramAdapter:
    def __init__(self, clean_links: CleanLinks) -> None:
        self._clean_links = clean_links
        self._owners: dict[str, int | None] = {}

    def register_handlers(self, application: Application) -> None:
        application.add_handler(BusinessConnectionHandler(self._handle_connection))
        application.add_handler(
            MessageHandler(
                (filters.UpdateType.MESSAGE & filters.ChatType.GROUPS)
                | filters.UpdateType.CHANNEL_POST
                | filters.UpdateType.BUSINESS_MESSAGES,
                self.handle,
            )
        )

    async def _handle_connection(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        if connection := update.business_connection:
            self._owners[connection.id] = _editable_owner(connection)

    async def _is_authorized_owner(self, message: Message, bot: Bot) -> bool:
        connection_id = message.business_connection_id
        if (
            message.chat.type != Chat.PRIVATE
            or not connection_id
            or message.from_user is None
            or message.sender_business_bot is not None
        ):
            return False

        if connection_id not in self._owners:
            # The account may have connected before this polling session started.
            connection = await bot.get_business_connection(connection_id)
            self._owners[connection_id] = _editable_owner(connection)
        return message.from_user.id == self._owners[connection_id]

    async def handle(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        message = update.effective_message
        if message is None or not (message.text or message.caption):
            return
        links = extract_links(message)
        if not links:
            return

        urls = tuple(links.values())
        try:
            if update.message is not None:
                # Anonymous admins can appear as a bot acting on behalf of the chat.
                bot_only = (
                    message.from_user is not None
                    and message.from_user.is_bot
                    and message.sender_chat is None
                )
                request = MessageLinks(Scope.GROUP, urls, bot_only=bot_only)
            elif update.channel_post is not None:
                request = MessageLinks(Scope.CHANNEL, urls)
            else:
                owner = await self._is_authorized_owner(message, context.bot)
                request = MessageLinks(Scope.PRIVATE, urls, authorized_owner=owner)

            plan = await self._clean_links.execute(request)
            await self.apply(message, links, plan)
        except (BadRequest, Forbidden) as error:
            if update.channel_post is not None:
                raise
            if update.message is not None:
                logger.warning("Telegram rejected a group reply: %s", error)
            else:
                # Telegram also enforces a per-chat window for business edits.
                logger.warning("Telegram rejected a private chat edit: %s", error)

    @staticmethod
    async def apply(
        message: Message, links: Mapping[MessageEntity, str], plan: DeliveryPlan
    ) -> None:
        if isinstance(plan, Reply):
            for reply in iter_link_replies(plan.ordered_targets):
                await message.reply_text(reply, do_quote=True)
        elif isinstance(plan, Edit) and (text := message.text or message.caption):
            entities = message.entities if message.text else message.caption_entities
            updated, adjusted = replace_links_in_text(
                text, entities, links, plan.replacements
            )
            if message.text:
                await message.edit_text(updated, entities=adjusted)
            else:
                await message.edit_caption(updated, caption_entities=adjusted)


def extract_links(message: Message) -> dict[MessageEntity, str]:
    """Return visible URLs and link targets in reading order."""
    types = [MessageEntity.URL, MessageEntity.TEXT_LINK]
    entities = (
        message.parse_entities(types)
        if message.text
        else message.parse_caption_entities(types)
    )
    links = {}
    for entity in sorted(entities, key=lambda item: item.offset):
        url = entity.url if entity.type == MessageEntity.TEXT_LINK else entities[entity]
        if url:
            links[entity] = url
    return links


def iter_link_replies(urls: Iterable[str]) -> Iterator[str]:
    """Fit the ordered targets into replies without splitting a link."""
    reply = ""
    for corrected in urls:
        if len(corrected) > MessageLimit.MAX_TEXT_LENGTH:
            continue
        if reply and len(reply) + 1 + len(corrected) > MessageLimit.MAX_TEXT_LENGTH:
            yield reply
            reply = ""
        reply = f"{reply}\n{corrected}" if reply else corrected

    if reply:
        yield reply


def _clone_entity(
    entity: MessageEntity,
    *,
    offset: int,
    length: int,
    url: str | None = None,
) -> MessageEntity:
    return MessageEntity(
        type=entity.type,
        offset=offset,
        length=length,
        url=entity.url if url is None else url,
        user=entity.user,
        language=entity.language,
        custom_emoji_id=entity.custom_emoji_id,
        api_kwargs=dict(entity.api_kwargs) if entity.api_kwargs else None,
    )


def replace_links_in_text(
    text: str,
    entities: Sequence[MessageEntity],
    links: Mapping[MessageEntity, str],
    replacements: Mapping[str, str],
) -> tuple[str, list[MessageEntity]]:
    # Telegram measures both offsets and lengths in UTF-16 code units.
    data = bytearray(text, "utf-16-le")
    edits = sorted(
        (
            entity.offset,
            entity.offset + entity.length,
            replacements[url].encode("utf-16-le"),
        )
        for entity, url in links.items()
        if entity.type == MessageEntity.URL and url in replacements
    )
    for start, end, replacement in reversed(edits):
        data[2 * start : 2 * end] = replacement

    def shifted(position: int) -> int:
        shift = 0
        for start, end, replacement in edits:
            if position <= start:
                break
            new_end = start + len(replacement) // 2
            if position < end:
                return min(position, new_end) + shift
            shift += new_end - end
        return position + shift

    updated = []
    for entity in entities:
        # Adjust both ends so formatting around a rewritten URL still fits.
        start = shifted(entity.offset)
        end = shifted(entity.offset + entity.length)
        if start == end:  # Formatting applied only to a removed query string.
            continue
        url = (
            replacements.get(entity.url)
            if entity.type == MessageEntity.TEXT_LINK and entity.url
            else None
        )
        updated.append(_clone_entity(entity, offset=start, length=end - start, url=url))

    return data.decode("utf-16-le"), updated
