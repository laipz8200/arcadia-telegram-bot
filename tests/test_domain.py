import pytest

from domain import Edit, Ignore, MessageLinks, Reply, Route, Scope


@pytest.mark.parametrize(
    ("message", "route"),
    [
        (MessageLinks(Scope.GROUP, ("link",)), Route.REPLY),
        (MessageLinks(Scope.GROUP, ("link",), bot_only=True), Route.IGNORE),
        (MessageLinks(Scope.CHANNEL, ("link",)), Route.EDIT),
        (MessageLinks(Scope.PRIVATE, ("link",)), Route.IGNORE),
        (MessageLinks(Scope.PRIVATE, ("link",), authorized_owner=True), Route.EDIT),
        (MessageLinks(Scope.GROUP, ()), Route.IGNORE),
        (MessageLinks(Scope.CHANNEL, ()), Route.IGNORE),
        (MessageLinks(Scope.PRIVATE, (), authorized_owner=True), Route.IGNORE),
    ],
)
def test_route_before_resolution(message: MessageLinks, route: Route) -> None:
    assert message.route() is route


def test_ineligible_message_cannot_produce_an_edit() -> None:
    message = MessageLinks(Scope.PRIVATE, ("original",))
    assert message.plan({"original": "clean"}) == Ignore()


def test_reply_lists_each_changed_target_once_in_reading_order() -> None:
    message = MessageLinks(Scope.GROUP, ("a", "b", "a", "missing", "c", "clean"))
    resolved = {"c": "first", "b": "second", "a": "first", "clean": "clean"}
    assert message.plan(resolved) == Reply(("first", "second"))


def test_edit_keeps_each_original_that_needs_replacement() -> None:
    message = MessageLinks(Scope.CHANNEL, ("a", "b", "a", "missing", "clean"))
    resolved = {"b": "target", "a": "target", "clean": "clean", "extra": "other"}
    assert message.plan(resolved) == Edit({"a": "target", "b": "target"})


@pytest.mark.parametrize("scope", [Scope.GROUP, Scope.CHANNEL])
def test_unchanged_and_unresolved_links_need_no_delivery(scope: Scope) -> None:
    message = MessageLinks(scope, ("clean", "missing"))
    assert message.plan({"clean": "clean"}) == Ignore()
