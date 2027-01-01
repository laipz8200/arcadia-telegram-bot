from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum, auto
from types import MappingProxyType


class Scope(Enum):
    GROUP = auto()
    CHANNEL = auto()
    PRIVATE = auto()


class Route(Enum):
    IGNORE = auto()
    REPLY = auto()
    EDIT = auto()


@dataclass(frozen=True)
class Ignore:
    """Leave the message untouched."""


@dataclass(frozen=True)
class Reply:
    ordered_targets: tuple[str, ...]


@dataclass(frozen=True)
class Edit:
    replacements: Mapping[str, str]


type DeliveryPlan = Ignore | Reply | Edit


@dataclass(frozen=True)
class MessageLinks:
    """Links in reading order and the sender facts needed to decide delivery."""

    scope: Scope
    urls: tuple[str, ...]
    bot_only: bool = False
    authorized_owner: bool = False

    def route(self) -> Route:
        if not self.urls:
            return Route.IGNORE
        if self.scope is Scope.GROUP:
            return Route.IGNORE if self.bot_only else Route.REPLY
        if self.scope is Scope.CHANNEL:
            return Route.EDIT
        if self.scope is Scope.PRIVATE and self.authorized_owner:
            return Route.EDIT
        return Route.IGNORE

    def plan(self, resolved: Mapping[str, str]) -> DeliveryPlan:
        route = self.route()
        if route is Route.IGNORE:
            return Ignore()

        # Resolver order can differ from the order of links in the message.
        changes = {
            url: target
            for url in self.urls
            if (target := resolved.get(url)) and target != url
        }
        if not changes:
            return Ignore()
        if route is Route.REPLY:
            return Reply(tuple(dict.fromkeys(changes.values())))
        return Edit(MappingProxyType(changes))
