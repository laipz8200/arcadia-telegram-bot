from collections.abc import Sequence
from urllib.parse import urlsplit

from telegram import MessageEntity


def _utf16_length(text: str) -> int:
    return sum(2 if ord(char) > 0xFFFF else 1 for char in text)


def _utf16_index_to_py_index(text: str, offset: int) -> int:
    count = 0
    for index, char in enumerate(text):
        if count >= offset:
            return index
        count += 2 if ord(char) > 0xFFFF else 1
    return len(text)


def _clone_entity(
    entity: MessageEntity,
    *,
    offset: int | None = None,
    length: int | None = None,
    url: str | None = None,
) -> MessageEntity:
    return MessageEntity(
        type=entity.type,
        offset=entity.offset if offset is None else offset,
        length=entity.length if length is None else length,
        url=entity.url if url is None else url,
        user=entity.user,
        language=entity.language,
        custom_emoji_id=entity.custom_emoji_id,
        api_kwargs=dict(entity.api_kwargs) if entity.api_kwargs else None,
    )


def replace_x_links_in_text(
    text: str, entities: Sequence[MessageEntity] | None
) -> tuple[str, list[MessageEntity] | None, bool]:
    if not entities:
        return text, None, False

    indexed_entities = list(enumerate(entities))
    ordered_entities = sorted(
        indexed_entities, key=lambda item: (item[1].offset, item[0])
    )
    updated_entities_by_index: dict[int, MessageEntity] = {}
    changed = False
    shift = 0

    for index, entity in ordered_entities:
        new_offset = entity.offset + shift
        new_entity = entity

        if entity.type == "text_link" and entity.url and "x.com" in entity.url:
            new_url = (
                urlsplit(entity.url.replace("x.com", "fixupx.com"))
                ._replace(query="")
                .geturl()
            )
            if new_url != entity.url:
                new_entity = _clone_entity(entity, offset=new_offset, url=new_url)
                changed = True

        if entity.type == "url":
            start_utf16 = new_offset
            end_utf16 = new_offset + entity.length
            start_index = _utf16_index_to_py_index(text, start_utf16)
            end_index = _utf16_index_to_py_index(text, end_utf16)
            segment = text[start_index:end_index]
            if "x.com" in segment:
                replaced = (
                    urlsplit(segment.replace("x.com", "fixupx.com"))
                    ._replace(query="")
                    .geturl()
                )
                if replaced != segment:
                    text = text[:start_index] + replaced + text[end_index:]
                    length_shift = _utf16_length(replaced) - _utf16_length(segment)
                    new_entity = _clone_entity(
                        entity,
                        offset=new_offset,
                        length=entity.length + length_shift,
                    )
                    changed = True
                    shift += length_shift
                elif new_offset != entity.offset:
                    new_entity = _clone_entity(entity, offset=new_offset)
            elif new_offset != entity.offset:
                new_entity = _clone_entity(entity, offset=new_offset)
        elif new_entity is entity and new_offset != entity.offset:
            new_entity = _clone_entity(entity, offset=new_offset)

        updated_entities_by_index[index] = new_entity

    updated_entities = [updated_entities_by_index[idx] for idx in range(len(entities))]
    return text, updated_entities, changed
