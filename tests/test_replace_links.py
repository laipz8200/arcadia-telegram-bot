import asyncio
from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest
from telegram import Chat, Message, MessageEntity

from bilibili import BilibiliResolver
from replace_links import corrected_links, message_links, replace_links_in_text


def rewrite(text: str, entities: list[MessageEntity] | None):
    message = Message(
        message_id=1,
        date=datetime.now(UTC),
        chat=Chat(1, Chat.CHANNEL),
        text=text,
        entities=entities,
    )
    resolver = AsyncMock(spec=BilibiliResolver)
    resolver.resolve.return_value = {}
    corrections = asyncio.run(corrected_links(message_links(message), resolver))
    updated, adjusted = replace_links_in_text(text, message.entities, corrections)
    return updated, adjusted, bool(corrections)


def test_plain_text_unchanged_without_entities() -> None:
    text = "x.com is down"
    updated_text, updated_entities, changed = rewrite(text, None)

    assert updated_text == text
    assert updated_entities == []
    assert changed is False


def test_url_entity_replaces_x_domain_and_preserves_entities() -> None:
    text = "Check https://x.com/test"
    entity = MessageEntity(type="url", offset=6, length=18)

    updated_text, updated_entities, changed = rewrite(text, [entity])

    assert updated_text == "Check https://fixupx.com/test"
    assert changed is True
    assert updated_entities is not None
    assert updated_entities[0].type == "url"
    assert updated_entities[0].offset == 6
    assert updated_entities[0].length == 23


def test_text_link_entity_updates_url_only() -> None:
    text = "Click here"
    entity = MessageEntity(
        type="text_link", offset=0, length=5, url="https://x.com/abc"
    )

    updated_text, updated_entities, changed = rewrite(text, [entity])

    assert updated_text == text
    assert changed is True
    assert updated_entities is not None
    assert updated_entities[0].url == "https://fixupx.com/abc"


@pytest.mark.parametrize("entity_type", ["url", "text_link"])
@pytest.mark.parametrize("fragment", ["", "#details"])
def test_rewrite_removes_tracking_query(entity_type: str, fragment: str) -> None:
    url = (
        "https://x.com/ZeroZ_JQ/status/2116077467098353778"
        "?a=EpVj0PtMIBEeA-jeqp0&s=20" + fragment
    )
    expected_url = "https://fixupx.com/ZeroZ_JQ/status/2116077467098353778" + fragment
    text = url if entity_type == "url" else "Click here"
    entity = MessageEntity(
        type=entity_type,
        offset=0,
        length=len(text),
        url=url if entity_type == "text_link" else None,
    )

    updated_text, updated_entities, changed = rewrite(text, [entity])

    assert changed is True
    assert updated_text == (expected_url if entity_type == "url" else text)
    assert updated_entities is not None
    assert updated_entities[0].offset == 0
    assert updated_entities[0].length == len(updated_text)
    assert updated_entities[0].url == (
        expected_url if entity_type == "text_link" else None
    )


@pytest.mark.parametrize(
    "other_url",
    ["https://example.org/?keep=true", "https://fixupx.com/test?keep=true", "x.com"],
)
def test_removing_tracking_query_shifts_following_entities(other_url: str) -> None:
    url = "https://x.com/test?a=tracker&s=20"
    text = f"😀 {url} {other_url}"
    entities = [
        MessageEntity(type="url", offset=3, length=len(url)),
        MessageEntity(type="url", offset=4 + len(url), length=len(other_url)),
    ]

    updated_text, updated_entities, changed = rewrite(text, entities)

    expected_url = "https://fixupx.com/test"
    assert updated_text == f"😀 {expected_url} {other_url}"
    assert changed is True
    assert updated_entities is not None
    assert updated_entities[0].offset == 3
    assert updated_entities[0].length == len(expected_url)
    assert updated_entities[1].offset == 4 + len(expected_url)
    assert updated_entities[1].length == len(other_url)


@pytest.mark.parametrize("entity_type", ["url", "text_link"])
@pytest.mark.parametrize(
    "url",
    [
        "x.com",
        "x.com/",
        "https://x.com",
        "https://x.com/",
        "https://x.com///",
        "x.com?next=/test",
        "https://x.com/#/details",
        "https://www.x.com/?s=20",
        "https://fixupx.com/user/status/123",
        "https://examplex.com/?keep=1",
        "https://x.com.example.org/?keep=1",
        "https://example.org/x.com?next=https://x.com",
    ],
)
def test_only_rewrite_x_links_with_a_path(entity_type: str, url: str) -> None:
    text = url if entity_type == "url" else "Link"
    entity = MessageEntity(
        type=entity_type,
        offset=0,
        length=len(text),
        url=url if entity_type == "text_link" else None,
    )

    updated_text, updated_entities, changed = rewrite(text, [entity])

    assert not changed
    assert updated_text == text
    assert updated_entities is not None
    assert updated_entities[0].url == entity.url
    assert updated_entities[0].length == len(text)


def test_bare_url_rewrites_only_the_host() -> None:
    text = "x.com/user/x.com?s=20#x.com"
    entity = MessageEntity(type="url", offset=0, length=len(text))

    updated_text, _, changed = rewrite(text, [entity])

    assert changed
    assert updated_text == "fixupx.com/user/x.com#x.com"


def test_shrinking_a_url_removes_formatting_on_discarded_tracking_parameters() -> None:
    clean = "https://www.bilibili.com/video/av123"
    tracking = "?share_source=copy"
    text = f"{clean}{tracking} end"
    link = MessageEntity("url", offset=0, length=len(clean + tracking))
    entities = [
        link,
        MessageEntity("bold", offset=len(clean), length=len(tracking)),
        MessageEntity("italic", offset=link.length + 1, length=3),
    ]

    updated, adjusted = replace_links_in_text(text, entities, {link: clean})

    assert updated == f"{clean} end"
    assert [(e.type, e.offset, e.length) for e in adjusted] == [
        ("url", 0, len(clean)),
        ("italic", len(clean) + 1, 3),
    ]
