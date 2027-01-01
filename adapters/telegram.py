import logging
from collections.abc import Iterable, Iterator, Mapping, Sequence
from time import monotonic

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
from bot_logging import error_fields, event, log_update
from domain import DeliveryPlan, Edit, Ignore, MessageLinks, Reply, Scope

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
        application.add_error_handler(self._handle_error)
        application.add_handler(BusinessConnectionHandler(self._handle_connection))
        application.add_handler(
            MessageHandler(
                (filters.UpdateType.MESSAGE & filters.ChatType.GROUPS)
                | filters.UpdateType.CHANNEL_POST
                | filters.UpdateType.BUSINESS_MESSAGES,
                self.handle,
            )
        )

    @staticmethod
    async def _handle_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
        error = context.error
        if error is None:
            return
        if update is None:
            logger.error(
                "Polling failed", extra=event("polling_failed", **error_fields(error))
            )
            return

        # Telegram creates a fresh callback context but passes the original
        # exception to every error handler. Preserve its type and identity.
        details = vars(error).pop("_arcadia_event", None)
        if details is None:
            details = event("update_failed", **error_fields(error))
            if isinstance(update, Update):
                details["update_id"] = update.update_id
        logger.error("Update failed", extra=details)

    async def _handle_connection(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        if connection := update.business_connection:
            owner = _editable_owner(connection)
            if connection.id in self._owners and self._owners[connection.id] == owner:
                return
            self._owners[connection.id] = owner
            with log_update(update.update_id):
                logger.info(
                    "Business connection updated",
                    extra=event(
                        "connection_updated",
                        enabled=connection.is_enabled,
                        editable=owner is not None,
                    ),
                )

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
        if message is None:
            return
        if update.message is not None:
            scope = Scope.GROUP
        elif update.channel_post is not None:
            scope = Scope.CHANNEL
        else:
            scope = Scope.PRIVATE

        with log_update(update.update_id):
            await self._handle_message(message, scope, context.bot)

    async def _handle_message(self, message: Message, scope: Scope, bot: Bot) -> None:
        started = monotonic()
        links = extract_links(message) if message.text or message.caption else {}
        details = dict(scope=scope.name.lower(), links=len(links))
        if not links:
            logger.debug(
                "Skipped message", extra=event("skipped", reason="no_links", **details)
            )
            return

        # Anonymous admins can appear as a bot acting on behalf of the chat.
        bot_only = (
            scope is Scope.GROUP
            and message.from_user is not None
            and message.from_user.is_bot
            and message.sender_chat is None
        )
        stage = "owner_lookup"
        counts: dict[str, int] = {}
        try:
            owner = scope is Scope.PRIVATE and await self._is_authorized_owner(
                message, bot
            )
            request = MessageLinks(
                scope, tuple(links.values()), bot_only=bot_only, authorized_owner=owner
            )
            stage = "resolve"
            plan = await self._clean_links.execute(request)
            if isinstance(plan, Ignore):
                reason = "no_changes"
                if bot_only:
                    reason = "bot_sender"
                elif scope is Scope.PRIVATE and not owner:
                    reason = "unauthorized_sender"
                logger.debug(
                    "Skipped message", extra=event("skipped", reason=reason, **details)
                )
                return

            if isinstance(plan, Reply):
                stage = "reply"
            else:
                stage = "edit_text" if message.text else "edit_caption"
            await self.apply(message, links, plan, counts)
        except Exception as error:
            event_name = {
                "owner_lookup": "owner_lookup_failed",
                "resolve": "resolution_failed",
            }.get(stage, "delivery_failed")
            failure = event(
                event_name,
                stage=stage,
                **details,
                **counts,
                **error_fields(error),
                duration_ms=round((monotonic() - started) * 1000),
            )
            if (
                scope is Scope.CHANNEL
                or stage == "resolve"
                or not isinstance(error, (BadRequest, Forbidden))
            ):
                vars(error)["_arcadia_event"] = failure
                raise
            if stage == "owner_lookup":
                label = "a business connection lookup"
            elif stage == "reply":
                label = "a group reply"
            else:
                label = "a private chat edit"
            logger.warning("Telegram rejected %s", label, extra=failure)
            return

        if isinstance(plan, Reply) and counts["replies_sent"] == 0:
            return
        logger.info(
            "Delivered links",
            extra=event(
                "delivery",
                action=stage,
                **details,
                **counts,
                duration_ms=round((monotonic() - started) * 1000),
            ),
        )

    @staticmethod
    async def apply(
        message: Message,
        links: Mapping[MessageEntity, str],
        plan: DeliveryPlan,
        counts: dict[str, int] | None = None,
    ) -> None:
        """Record progress after each successful API call, even for split replies."""
        if counts is None:
            counts = {}
        if isinstance(plan, Reply):
            counts["replies_sent"] = 0
            for reply in iter_link_replies(plan.ordered_targets):
                await message.reply_text(reply, do_quote=True)
                counts["replies_sent"] += 1
            counts["targets"] = sum(
                len(url) <= MessageLimit.MAX_TEXT_LENGTH for url in plan.ordered_targets
            )
            if oversized := len(plan.ordered_targets) - counts["targets"]:
                logger.warning(
                    "Skipped oversized links",
                    extra=event(
                        "skipped", scope="group", reason="oversized", skipped=oversized
                    ),
                )
        elif isinstance(plan, Edit) and (text := message.text or message.caption):
            entities = message.entities if message.text else message.caption_entities
            updated, adjusted = replace_links_in_text(
                text, entities, links, plan.replacements
            )
            if message.text:
                await message.edit_text(updated, entities=adjusted)
            else:
                await message.edit_caption(updated, caption_entities=adjusted)
            counts["replacements"] = sum(
                url in plan.replacements for url in links.values()
            )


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
