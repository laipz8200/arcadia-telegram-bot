import re
from collections.abc import Iterable
from urllib.parse import urlsplit

# Require a nonempty path segment before any query or fragment.
_X_HOST = re.compile(r"^((?:https?:)?//)?(?:www\.)?x\.com(?=/+[^/?#\s])", re.IGNORECASE)


class XResolver:
    async def resolve(self, urls: Iterable[str]) -> dict[str, str]:
        targets = {}
        for url in urls:
            # Match only the host, including in bare URLs. Edits can return as updates.
            rewritten, count = _X_HOST.subn(r"\1fixupx.com", url)
            if count:
                targets[url] = urlsplit(rewritten)._replace(query="").geturl()
        return targets
