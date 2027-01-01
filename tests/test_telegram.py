import asyncio
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from telegram import Bot, BusinessConnection, Update
from telegram.constants import MessageLimit
from telegram.error import BadRequest, Forbidden
from telegram.ext import Application, ContextTypes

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
SHORT = "https://b23.tv/AbC123x"
VIDEO = "https://www.bilibili.com/video/BV1GJ411x7h7"
MESSAGE = {
    "message_id": 42,
    "date": 2,
    "chat": {"id": CONTACT["id"], "type": "private"},
    "from": OWNER,
    "business_connection_id": CONNECTION["id"],
}
TEXT = {"text": URL, "entities": [{"type": "url", "offset": 0, "length": len(URL)}]}
GROUP_MESSAGE = {
    "message_id": 43,
    "date": 2,
    "chat": {"id": -1, "type": "group"},
    "from": CONTACT,
}


@pytest.fixture
def bot() -> MagicMock:
    bot = MagicMock(spec=Bot)
    bot.get_business_connection.return_value = BusinessConnection.de_json(
        CONNECTION, bot
    )
    return bot


def dispatch(bot: MagicMock, *updates: dict, http: AsyncMock | None = None) -> None:
    errors = []

    async def record_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
        errors.append(context.error)

    def unexpected_request(request: httpx.Request) -> None:
        pytest.fail(f"Unexpected HTTP request to {request.url}")

    async def process() -> None:
        handler = http or unexpected_request
        async with (
            Application.builder().bot(bot).build() as application,
            httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client,
        ):
            register_handlers(application, client)
            application.add_error_handler(record_error)
            for index, data in enumerate(updates):
                update = Update.de_json({"update_id": index, **data}, bot)
                await application.process_update(update)
                if errors:
                    raise errors[0]

    asyncio.run(process())


@pytest.mark.parametrize("chat_type", ["group", "supergroup"])
def test_group_replies_with_only_distinct_corrected_links(
    bot: MagicMock, chat_type: str
) -> None:
    other = "x.com/another?s=20"
    message = {
        **GROUP_MESSAGE,
        "chat": {"id": -1, "type": chat_type},
        "text": f"😀 {URL} {other} again",
        "entities": [
            {"type": "url", "offset": 3, "length": len(URL)},
            {"type": "url", "offset": 4 + len(URL), "length": len(other)},
            {
                "type": "text_link",
                "offset": 5 + len(URL) + len(other),
                "length": 5,
                "url": URL.replace("?s=20", "?s=21"),
            },
        ],
    }

    dispatch(bot, {"message": message})

    bot.send_message.assert_awaited_once()
    reply = bot.send_message.await_args.kwargs
    assert reply["chat_id"] == -1
    assert reply["reply_parameters"].message_id == message["message_id"]
    assert reply["text"] == f"{CLEAN_URL}\nfixupx.com/another"
    bot.edit_message_text.assert_not_awaited()
    bot.edit_message_caption.assert_not_awaited()
    bot.delete_message.assert_not_awaited()
    bot.get_business_connection.assert_not_awaited()


def test_supergroup_caption_reply_stays_in_topic(bot: MagicMock) -> None:
    message = {
        **GROUP_MESSAGE,
        "chat": {"id": -2, "type": "supergroup", "is_forum": True},
        "is_topic_message": True,
        "message_thread_id": 7,
        "caption": f"Read {URL}",
        "caption_entities": [
            {"type": "text_link", "offset": 0, "length": 4, "url": "https://x.com/a"},
            {"type": "url", "offset": 5, "length": len(URL)},
        ],
    }

    dispatch(bot, {"message": message})

    bot.send_message.assert_awaited_once()
    reply = bot.send_message.await_args.kwargs
    assert reply["chat_id"] == -2
    assert reply["message_thread_id"] == 7
    assert reply["reply_parameters"].message_id == message["message_id"]
    assert reply["text"] == f"https://fixupx.com/a\n{CLEAN_URL}"
    bot.edit_message_caption.assert_not_awaited()
    bot.delete_message.assert_not_awaited()


def test_group_splits_long_replies_between_links(bot: MagicMock) -> None:
    paths = [letter * 1500 for letter in "abc"]
    message = {
        **GROUP_MESSAGE,
        "text": "a b c",
        "entities": [
            {
                "type": "text_link",
                "offset": 2 * index,
                "length": 1,
                "url": f"https://x.com/{path}",
            }
            for index, path in enumerate(paths)
        ],
    }

    dispatch(bot, {"message": message})

    replies = [call.kwargs for call in bot.send_message.await_args_list]
    first, second, third = [f"https://fixupx.com/{path}" for path in paths]
    assert [reply["text"] for reply in replies] == [f"{first}\n{second}", third]
    for reply in replies:
        assert reply["reply_parameters"].message_id == message["message_id"]


def test_group_skips_oversized_target_without_losing_the_next_link(
    bot: MagicMock,
) -> None:
    oversized = "https://x.com/" + "a" * MessageLimit.MAX_TEXT_LENGTH
    message = {
        **GROUP_MESSAGE,
        "text": "First Next",
        "entities": [
            {"type": "text_link", "offset": 0, "length": 5, "url": oversized},
            {"type": "text_link", "offset": 6, "length": 4, "url": URL},
        ],
    }
    dispatch(bot, {"message": message})

    bot.send_message.assert_awaited_once()
    assert bot.send_message.await_args.kwargs["text"] == CLEAN_URL


@pytest.mark.parametrize(
    "url",
    ["x.com", "https://x.com/?next=/user", CLEAN_URL, "https://example.org/x.com"],
)
def test_group_skips_links_that_need_no_correction(bot: MagicMock, url: str) -> None:
    message = {
        **GROUP_MESSAGE,
        "text": url,
        "entities": [{"type": "url", "offset": 0, "length": len(url)}],
    }
    dispatch(bot, {"message": message})

    bot.send_message.assert_not_awaited()


def test_group_ignores_edits_bot_messages_and_unlinked_text(bot: MagicMock) -> None:
    message = {**GROUP_MESSAGE, **TEXT}
    dispatch(
        bot,
        {"edited_message": message},
        {"message": {**message, "from": {**CONTACT, "is_bot": True}}},
        {"message": {**message, "entities": []}},
    )

    bot.send_message.assert_not_awaited()
    bot.edit_message_text.assert_not_awaited()
    bot.delete_message.assert_not_awaited()


def test_group_replies_to_anonymous_admin_posting_as_the_chat(bot: MagicMock) -> None:
    message = {
        **GROUP_MESSAGE,
        **TEXT,
        "from": {**CONTACT, "is_bot": True},
        "sender_chat": GROUP_MESSAGE["chat"],
    }
    dispatch(bot, {"message": message})

    bot.send_message.assert_awaited_once()
    reply = bot.send_message.await_args.kwargs
    assert reply["text"] == CLEAN_URL
    assert reply["reply_parameters"].message_id == message["message_id"]


@pytest.mark.parametrize("error", [BadRequest("Message gone"), Forbidden("Denied")])
def test_rejected_group_reply_leaves_original_untouched(
    bot: MagicMock, error, caplog
) -> None:
    bot.send_message.side_effect = error
    dispatch(bot, {"message": {**GROUP_MESSAGE, **TEXT}})

    bot.send_message.assert_awaited_once()
    assert "Telegram rejected a group reply" in caplog.text
    bot.edit_message_text.assert_not_awaited()
    bot.delete_message.assert_not_awaited()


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


@pytest.mark.parametrize("error", [BadRequest("Message gone"), Forbidden("Denied")])
def test_rejected_channel_edit_reaches_application_error_handler(
    bot: MagicMock, error
) -> None:
    post = {"message_id": 1, "date": 2, "chat": {"id": -1, "type": "channel"}, **TEXT}
    bot.edit_message_text.side_effect = error
    with pytest.raises(type(error)) as caught:
        dispatch(bot, {"channel_post": post})

    assert caught.value is error
    bot.send_message.assert_not_awaited()


def test_channel_edits_repeated_visible_and_labeled_links(bot: MagicMock) -> None:
    post = {
        "message_id": 1,
        "date": 2,
        "chat": {"id": -1, "type": "channel"},
        "text": f"{URL} Read {URL}",
        "entities": [
            {"type": "url", "offset": 0, "length": len(URL)},
            {"type": "text_link", "offset": len(URL) + 1, "length": 4, "url": URL},
            {"type": "url", "offset": len(URL) + 6, "length": len(URL)},
        ],
    }
    dispatch(bot, {"channel_post": post})

    bot.edit_message_text.assert_awaited_once()
    edit = bot.edit_message_text.await_args.kwargs
    assert edit["text"] == f"{CLEAN_URL} Read {CLEAN_URL}"
    assert [(e.type, e.offset, e.length, e.url) for e in edit["entities"]] == [
        ("url", 0, len(CLEAN_URL), None),
        ("text_link", len(CLEAN_URL) + 1, 4, CLEAN_URL),
        ("url", len(CLEAN_URL) + 6, len(CLEAN_URL), None),
    ]


def test_unlinked_private_message_skips_connection_lookup(bot: MagicMock) -> None:
    dispatch(bot, {"business_message": {**MESSAGE, "text": "Hello"}})

    bot.get_business_connection.assert_not_awaited()
    bot.edit_message_text.assert_not_awaited()
    bot.send_message.assert_not_awaited()


def test_rejected_owner_lookup_never_resolves_private_links(
    bot: MagicMock, caplog
) -> None:
    bot.get_business_connection.side_effect = Forbidden("Denied")
    message = {
        **MESSAGE,
        "text": SHORT,
        "entities": [{"type": "url", "offset": 0, "length": len(SHORT)}],
    }
    dispatch(bot, {"business_message": message})

    bot.get_business_connection.assert_awaited_once_with(CONNECTION["id"])
    assert "Telegram rejected a private chat edit" in caplog.text
    bot.edit_message_text.assert_not_awaited()
    bot.send_message.assert_not_awaited()


def test_group_resolves_concurrently_and_deduplicates_in_reading_order(
    bot: MagicMock,
) -> None:
    second_started = asyncio.Event()
    other = "https://www.bilibili.com/video/av123"

    async def respond(request: httpx.Request) -> httpx.Response:
        if str(request.url) == SHORT:
            await asyncio.wait_for(second_started.wait(), timeout=1)
            return httpx.Response(302, headers={"Location": f"{VIDEO}/?p=2&share=xyz"})
        second_started.set()
        return httpx.Response(302, headers={"Location": other})

    http = AsyncMock(side_effect=respond)
    links = [SHORT, URL, "b23.tv/Another", f"{VIDEO}?share=xyz&p=2", f"{SHORT}?p=4"]
    message = {
        **GROUP_MESSAGE,
        "text": "a b c d e",
        "entities": [
            {"type": "text_link", "offset": 2 * i, "length": 1, "url": url}
            for i, url in enumerate(links)
        ],
    }
    dispatch(bot, {"message": message}, http=http)

    assert http.await_count == 2
    bot.send_message.assert_awaited_once()
    assert bot.send_message.await_args.kwargs["text"] == (
        f"{VIDEO}?p=2\n{CLEAN_URL}\n{other}\n{VIDEO}?p=4"
    )
    bot.edit_message_text.assert_not_awaited()


def test_channel_expands_visible_link_and_preserves_formatting(bot: MagicMock) -> None:
    http = AsyncMock(return_value=httpx.Response(302, headers={"Location": VIDEO}))
    post = {
        "message_id": 1,
        "date": 2,
        "chat": {"id": -1, "type": "channel"},
        "text": f"😀 {SHORT} {URL} end",
        "entities": [
            {"type": "bold", "offset": 3, "length": len(SHORT) + 1 + len(URL)},
            {"type": "url", "offset": 3, "length": len(SHORT)},
            {"type": "url", "offset": 4 + len(SHORT), "length": len(URL)},
            {"type": "italic", "offset": 5 + len(SHORT) + len(URL), "length": 3},
        ],
    }
    dispatch(bot, {"channel_post": post}, http=http)

    bot.edit_message_text.assert_awaited_once()
    edit = bot.edit_message_text.await_args.kwargs
    assert edit["text"] == f"😀 {VIDEO} {CLEAN_URL} end"
    assert [(e.type, e.offset, e.length) for e in edit["entities"]] == [
        ("bold", 3, len(VIDEO) + 1 + len(CLEAN_URL)),
        ("url", 3, len(VIDEO)),
        ("url", 4 + len(VIDEO), len(CLEAN_URL)),
        ("italic", 5 + len(VIDEO) + len(CLEAN_URL), 3),
    ]


def test_private_caption_edit_preserves_label_and_skips_clean_update(
    bot: MagicMock,
) -> None:
    clean = f"{VIDEO}?p=3"
    http = AsyncMock(
        return_value=httpx.Response(302, headers={"Location": clean + "&t=12"})
    )

    def caption(url: str) -> dict:
        return {
            **MESSAGE,
            "caption": "Watch",
            "caption_entities": [
                {"type": "text_link", "offset": 0, "length": 5, "url": url}
            ],
        }

    dispatch(
        bot,
        {"edited_business_message": caption(SHORT)},
        {"edited_business_message": caption(clean)},
        http=http,
    )

    http.assert_awaited_once()
    bot.edit_message_caption.assert_awaited_once()
    edit = bot.edit_message_caption.await_args.kwargs
    assert edit["caption"] == "Watch"
    assert edit["caption_entities"][0].url == clean


def test_ignored_messages_never_resolve_short_links(bot: MagicMock) -> None:
    http = AsyncMock()
    short_link = {
        "text": SHORT,
        "entities": [{"type": "url", "offset": 0, "length": len(SHORT)}],
    }
    dispatch(
        bot,
        {"business_message": {**MESSAGE, **short_link, "from": CONTACT}},
        {"business_connection": {**CONNECTION, "is_enabled": False}},
        {"edited_business_message": {**MESSAGE, **short_link}},
        {"edited_message": {**GROUP_MESSAGE, **short_link}},
        {
            "message": {
                **GROUP_MESSAGE,
                **short_link,
                "from": {**CONTACT, "is_bot": True},
            }
        },
        http=http,
    )

    http.assert_not_awaited()
    bot.edit_message_text.assert_not_awaited()
    bot.send_message.assert_not_awaited()


def test_unresolved_short_links_stay_untouched_alongside_x_links(
    bot: MagicMock,
) -> None:
    http = AsyncMock(side_effect=httpx.ReadTimeout("timeout"))
    message = {
        **MESSAGE,
        "text": f"{SHORT} {URL}",
        "entities": [
            {"type": "url", "offset": 0, "length": len(SHORT)},
            {"type": "url", "offset": len(SHORT) + 1, "length": len(URL)},
        ],
    }
    dispatch(bot, {"business_message": message}, http=http)

    assert bot.edit_message_text.await_args.kwargs["text"] == f"{SHORT} {CLEAN_URL}"


def test_group_skips_non_video_redirects_and_already_clean_links(
    bot: MagicMock,
) -> None:
    http = AsyncMock(
        return_value=httpx.Response(
            302, headers={"Location": "https://live.bilibili.com/123"}
        )
    )
    clean = f"{VIDEO}?p=2"
    message = {
        **GROUP_MESSAGE,
        "caption": f"{clean} {SHORT}",
        "caption_entities": [
            {"type": "url", "offset": 0, "length": len(clean)},
            {"type": "url", "offset": len(clean) + 1, "length": len(SHORT)},
        ],
    }
    dispatch(bot, {"message": message}, http=http)

    http.assert_awaited_once()
    bot.send_message.assert_not_awaited()
