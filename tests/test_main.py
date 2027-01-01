import asyncio
from unittest.mock import MagicMock

import pytest
from telegram import Bot, BusinessConnection, Update
from telegram.error import BadRequest, Forbidden
from telegram.ext import Application

from main import register_handlers

OWNER = {"id": 10, "first_name": "Owner", "is_bot": False}
CONTACT = {"id": 20, "first_name": "Contact", "is_bot": False}
CONNECTION = {
    "id": "connection",
    "user": OWNER,
    "user_chat_id": OWNER["id"],
    "date": 1,
    "is_enabled": True,
    "rights": {"can_reply": True},
}
URL = "https://x.com/user/status/123?s=20#details"
CLEAN_URL = "https://fixupx.com/user/status/123#details"
MESSAGE = {
    "message_id": 42,
    "date": 2,
    "chat": {"id": CONTACT["id"], "type": "private"},
    "from": OWNER,
    "business_connection_id": CONNECTION["id"],
}
TEXT = {"text": URL, "entities": [{"type": "url", "offset": 0, "length": len(URL)}]}


@pytest.fixture
def bot() -> MagicMock:
    bot = MagicMock(spec=Bot)
    bot.get_business_connection.return_value = BusinessConnection.de_json(
        CONNECTION, bot
    )
    return bot


def dispatch(bot: MagicMock, *updates: dict) -> None:
    async def process() -> None:
        async with Application.builder().bot(bot).build() as application:
            register_handlers(application)
            for index, data in enumerate(updates):
                update = Update.de_json({"update_id": index, **data}, bot)
                await application.process_update(update)

    asyncio.run(process())


def test_existing_connection_edits_outgoing_message_once(bot: MagicMock) -> None:
    dispatch(
        bot,
        {"business_message": {**MESSAGE, **TEXT}},
        {
            "edited_business_message": {
                **MESSAGE,
                "text": CLEAN_URL,
                "entities": [{"type": "url", "offset": 0, "length": len(CLEAN_URL)}],
            }
        },
    )

    bot.get_business_connection.assert_awaited_once_with(CONNECTION["id"])
    bot.edit_message_text.assert_awaited_once()
    edit = bot.edit_message_text.await_args.kwargs
    assert edit["business_connection_id"] == CONNECTION["id"]
    assert edit["chat_id"] == CONTACT["id"]
    assert edit["message_id"] == MESSAGE["message_id"]
    assert edit["text"] == CLEAN_URL
    assert edit["entities"][0].length == len(CLEAN_URL)


def test_edited_caption_uses_connection_update_and_preserves_label(
    bot: MagicMock,
) -> None:
    caption = {
        **MESSAGE,
        "caption": "Look",
        "caption_entities": [
            {"type": "text_link", "offset": 0, "length": 4, "url": URL}
        ],
    }
    dispatch(
        bot, {"business_connection": CONNECTION}, {"edited_business_message": caption}
    )

    bot.get_business_connection.assert_not_awaited()
    bot.edit_message_caption.assert_awaited_once()
    edit = bot.edit_message_caption.await_args.kwargs
    assert edit["business_connection_id"] == CONNECTION["id"]
    assert edit["caption"] == "Look"
    assert edit["caption_entities"][0].url == CLEAN_URL


@pytest.mark.parametrize(
    "changes",
    [
        {"from": CONTACT},
        {"from": None},
        {"sender_business_bot": {"id": 30, "first_name": "Bot", "is_bot": True}},
        {"business_connection_id": None},
        {"chat": {"type": "group", "id": -1}},
        {"entities": []},
    ],
)
def test_skip_ineligible_messages(bot: MagicMock, changes: dict) -> None:
    dispatch(bot, {"business_message": {**MESSAGE, **TEXT, **changes}})

    bot.edit_message_text.assert_not_awaited()
    bot.edit_message_caption.assert_not_awaited()
    bot.send_message.assert_not_awaited()


@pytest.mark.parametrize(
    "changes", [{"is_enabled": False}, {"rights": {}}, {"rights": None}]
)
def test_connection_update_revokes_permission(bot: MagicMock, changes: dict) -> None:
    dispatch(
        bot,
        {"business_connection": CONNECTION},
        {"business_connection": {**CONNECTION, **changes}},
        {"business_message": {**MESSAGE, **TEXT}},
    )

    bot.get_business_connection.assert_not_awaited()
    bot.edit_message_text.assert_not_awaited()


@pytest.mark.parametrize(
    "error", [BadRequest("Message can't be edited"), Forbidden("Denied")]
)
def test_rejected_edit_does_not_send_a_reply(bot: MagicMock, error, caplog) -> None:
    bot.edit_message_text.side_effect = error
    dispatch(bot, {"business_message": {**MESSAGE, **TEXT}})

    assert "Telegram rejected a private chat edit" in caplog.text
    bot.send_message.assert_not_awaited()


def test_channel_posts_still_work_and_ordinary_dms_are_ignored(bot: MagicMock) -> None:
    post = {"message_id": 1, "date": 2, "chat": {"id": -1, "type": "channel"}, **TEXT}
    dm = {"message_id": 2, "date": 3, "chat": MESSAGE["chat"], "from": CONTACT, **TEXT}
    dispatch(
        bot, {"channel_post": post}, {"edited_channel_post": post}, {"message": dm}
    )

    bot.get_business_connection.assert_not_awaited()
    bot.edit_message_text.assert_awaited_once()
    edit = bot.edit_message_text.await_args.kwargs
    assert edit["chat_id"] == -1
    assert edit["business_connection_id"] is None
    assert edit["text"] == CLEAN_URL
    bot.send_message.assert_not_awaited()
