from collections.abc import Iterable
from typing import Protocol

from domain import DeliveryPlan, Ignore, MessageLinks, Route


class LinkResolver(Protocol):
    async def resolve(self, urls: Iterable[str]) -> dict[str, str]:
        """Map recognized URLs to their targets, omitting unresolved links."""
        ...


class CleanLinks:
    def __init__(self, resolvers: Iterable[LinkResolver]) -> None:
        self._resolvers = tuple(resolvers)

    async def execute(self, message: MessageLinks) -> DeliveryPlan:
        # A resolver may perform network I/O, even for a single URL.
        if message.route() is Route.IGNORE:
            return Ignore()

        pending = dict.fromkeys(message.urls)
        resolved = {}
        for resolver in self._resolvers:
            if not pending:
                break
            targets = await resolver.resolve(tuple(pending))
            # The first match wins. Only original URLs can enter a batch.
            for url, target in targets.items():
                if url in pending:
                    resolved[url] = target
                    del pending[url]
        return message.plan(resolved)
