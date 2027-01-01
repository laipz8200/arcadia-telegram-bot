from collections.abc import Iterable, Iterator, Mapping, Sequence

from telegram import Message, MessageEntity
from telegram.constants import MessageLimit


def message_links(message: Message) -> dict[MessageEntity, str]:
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
