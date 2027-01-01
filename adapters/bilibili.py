import asyncio
import logging
import re
from collections import OrderedDict
from collections.abc import Iterable
from dataclasses import dataclass
from time import monotonic
from urllib.parse import parse_qsl, urlsplit

import httpx

from bot_logging import event

logger = logging.getLogger(__name__)

_VIDEO_ID = re.compile(r"BV[A-Za-z0-9]{10}|av[0-9]+")
_VIDEO = re.compile(
    r"(?:(?:https?:)?//)?(?:(?:www|m)\.)?bilibili\.com/video/([a-z0-9]+)/?(?=[?#]|$)",
    re.IGNORECASE | re.ASCII,
)
_SHORT = re.compile(
    r"(?:(?:https?:)?//)?b23\.tv/([a-z0-9]+)/?(?=[?#]|$)", re.IGNORECASE | re.ASCII
)
_CACHE_SIZE = 1024
_CACHE_TTL_SECONDS = 3600


@dataclass(frozen=True)
class _CachedVideo:
    video_id: str
    part: str | None
    expires_at: float


def _part(url: str) -> str | None:
    for key, value in parse_qsl(urlsplit(url).query):
        if key == "p" and re.fullmatch(r"[1-9][0-9]*", value):
            return value
    return None


def _video_url(video_id: str, part: str | None) -> str:
    url = f"https://www.bilibili.com/video/{video_id}"
    return f"{url}?p={part}" if part else url


class BilibiliResolver:
    """Resolve each distinct short code once, without visiting the destination."""

    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client
        self._cache: OrderedDict[str, _CachedVideo] = OrderedDict()

    async def _resolve_code(self, code: str) -> _CachedVideo | None:
        cached = self._cache.get(code)
        if cached and cached.expires_at > monotonic():
            self._cache.move_to_end(code)
            logger.debug(
                "Reused short link",
                extra=event("lookup", resolver="bilibili", source="cache"),
            )
            return cached

        started = monotonic()
        try:
            response = await self._client.head(
                f"https://b23.tv/{code}", follow_redirects=False, timeout=3.0
            )
        except (httpx.HTTPError, httpx.InvalidURL) as error:
            logger.warning(
                "Short link lookup failed",
                extra=event(
                    "lookup_failed",
                    resolver="bilibili",
                    error=type(error).__name__,
                    duration_ms=round((monotonic() - started) * 1000),
                ),
            )
            return None

        details = dict(
            resolver="bilibili",
            status=response.status_code,
            duration_ms=round((monotonic() - started) * 1000),
        )
        if not response.has_redirect_location:
            logger.warning(
                "Short link did not redirect",
                extra=event("lookup_failed", reason="no_redirect", **details),
            )
            return None
        location = response.headers["location"]
        match = _VIDEO.match(location)
        if (
            not match
            or not _VIDEO_ID.fullmatch(match[1])
            or not urlsplit(location).netloc
        ):
            logger.debug(
                "Skipped non-video redirect",
                extra=event("lookup", reason="non_video", **details),
            )
            return None

        target = _CachedVideo(
            match[1], _part(location), monotonic() + _CACHE_TTL_SECONDS
        )
        self._cache[code] = target
        self._cache.move_to_end(code)
        if len(self._cache) > _CACHE_SIZE:
            self._cache.popitem(last=False)
        logger.debug(
            "Resolved short link", extra=event("lookup", source="redirect", **details)
        )
        return target

    async def resolve(self, urls: Iterable[str]) -> dict[str, str]:
        videos = {}
        pending: dict[str, list[str]] = {}
        for url in urls:
            short = _SHORT.match(url)
            match = short or _VIDEO.match(url)
            if not match:
                continue
            code = match[1]
            if _VIDEO_ID.fullmatch(code):
                videos[url] = _video_url(code, _part(url))
            elif short:
                pending.setdefault(code, []).append(url)

        logger.debug(
            "Matched Bilibili links",
            extra=event(
                "resolution",
                resolver="bilibili",
                direct=len(videos),
                short_codes=len(pending),
            ),
        )
        if not pending:
            return videos

        targets = await asyncio.gather(*(self._resolve_code(code) for code in pending))
        for originals, target in zip(pending.values(), targets, strict=True):
            if not target:
                continue
            for url in originals:
                # Cache the redirect's part, never a caller's explicit override.
                videos[url] = _video_url(target.video_id, _part(url) or target.part)
        return videos
