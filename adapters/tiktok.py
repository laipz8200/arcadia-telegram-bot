import logging
import re
from collections.abc import Iterable

from bot_logging import event

logger = logging.getLogger(__name__)

_TIKTOK = re.compile(
    r"((?:https?:)?//)?((?:www|m|vm|vt)\.)?tiktok\.com"
    r"(/[^?#]*)(?:\?[^#]*)?(#.*)?",
    re.IGNORECASE | re.ASCII,
)
_SHORT_PATH = re.compile(r"/[\w-]+/?", re.ASCII)
_POST_PATH = re.compile(r"/(?:t/[\w-]+|@[\w.]+/video/\d+)/?", re.ASCII)


class TikTokResolver:
    """Keep short codes intact so TikTokFix can resolve them at preview time."""

    async def resolve(self, urls: Iterable[str]) -> dict[str, str]:
        targets = {}
        for url in urls:
            match = _TIKTOK.fullmatch(url)
            if not match:
                continue
            prefix, subdomain, path, fragment = match.groups("")
            subdomain = subdomain.lower()
            pattern = _SHORT_PATH if subdomain in {"vm.", "vt."} else _POST_PATH
            if pattern.fullmatch(path):
                targets[url] = f"{prefix}{subdomain}tiktokfix.com{path}{fragment}"
        logger.debug(
            "Matched TikTok links",
            extra=event("resolution", resolver="tiktok", matches=len(targets)),
        )
        return targets
