from telegram import MessageEntity

from replace_links import replace_x_links_in_text


def test_plain_text_unchanged_without_entities() -> None:
    text = "x.com is down"
    updated_text, updated_entities, changed = replace_x_links_in_text(text, None)

    assert updated_text == text
    assert updated_entities is None
    assert changed is False


def test_url_entity_replaces_x_domain_and_preserves_entities() -> None:
    text = "Check https://x.com/test"
    entity = MessageEntity(type="url", offset=6, length=18)

    updated_text, updated_entities, changed = replace_x_links_in_text(text, [entity])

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

    updated_text, updated_entities, changed = replace_x_links_in_text(text, [entity])

    assert updated_text == text
    assert changed is True
    assert updated_entities is not None
    assert updated_entities[0].url == "https://fixupx.com/abc"
