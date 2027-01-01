import asyncio
from unittest.mock import AsyncMock

import pytest

from application import CleanLinks, LinkResolver
from domain import Edit, Ignore, MessageLinks, Reply, Scope


@pytest.mark.parametrize(
    "message",
    [
        MessageLinks(Scope.GROUP, ("url",), bot_only=True),
        MessageLinks(Scope.PRIVATE, ("url",)),
        MessageLinks(Scope.CHANNEL, ()),
    ],
)
def test_ignore_before_calling_any_resolver(message: MessageLinks) -> None:
    resolver = AsyncMock(spec=LinkResolver)
    plan = asyncio.run(CleanLinks([resolver]).execute(message))

    assert plan == Ignore()
    resolver.resolve.assert_not_awaited()


def test_batches_only_remaining_originals_and_preserves_reading_order() -> None:
    first = AsyncMock(spec=LinkResolver)
    first.resolve.return_value = {"c": "third", "b": "second", "clean": "clean"}
    second = AsyncMock(spec=LinkResolver)
    second.resolve.return_value = {"a": "first", "b": "conflict"}
    message = MessageLinks(Scope.GROUP, ("a", "b", "a", "clean", "c", "missing"))

    plan = asyncio.run(CleanLinks([first, second]).execute(message))

    first.resolve.assert_awaited_once_with(("a", "b", "clean", "c", "missing"))
    second.resolve.assert_awaited_once_with(("a", "missing"))
    assert plan == Reply(("first", "second", "third"))


def test_stops_when_all_originals_are_resolved() -> None:
    first = AsyncMock(spec=LinkResolver)
    first.resolve.return_value = {"a": "target"}
    unused = AsyncMock(spec=LinkResolver)
    message = MessageLinks(Scope.PRIVATE, ("a", "a"), authorized_owner=True)

    plan = asyncio.run(CleanLinks([first, unused]).execute(message))

    assert plan == Edit({"a": "target"})
    first.resolve.assert_awaited_once_with(("a",))
    unused.resolve.assert_not_awaited()


def test_no_resolvers_leaves_message_untouched() -> None:
    message = MessageLinks(Scope.CHANNEL, ("url",))
    assert asyncio.run(CleanLinks([]).execute(message)) == Ignore()
