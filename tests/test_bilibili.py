import asyncio
import logging
from unittest.mock import AsyncMock

import httpx
import pytest

from adapters import bilibili
from adapters.bilibili import BilibiliResolver

SHORT = "https://b23.tv/AbC123x"
VIDEO = "https://www.bilibili.com/video/BV1GJ411x7h7"
AV = "https://www.bilibili.com/video/av80433022"


def redirect(target: str) -> httpx.Response:
    return httpx.Response(302, headers={"Location": target})


def test_direct_ids_are_local_and_keep_only_a_valid_part() -> None:
    urls = {
        "b23.tv/BV1GJ411x7h7?share_source=copy&p=2#details": f"{VIDEO}?p=2",
        "http://B23.TV/av80433022/?spm_id_from=123": AV,
        "https://m.bilibili.com/video/av80433022?p=1&t=42": f"{AV}?p=1",
        "//bilibili.com/video/BV1GJ411x7h7/": VIDEO,
        f"{VIDEO}?share=abc&p=3&share_medium=ios": f"{VIDEO}?p=3",
        f"{VIDEO}?p=0": VIDEO,
        f"{VIDEO}?p=2%26share_source%3Dabc": VIDEO,
        f"{AV}?p=2&p=3": f"{AV}?p=2",
        f"{AV}?p=4": f"{AV}?p=4",
    }
    client = AsyncMock(spec=httpx.AsyncClient)
    resolver = BilibiliResolver(client)
    assert asyncio.run(resolver.resolve(urls)) == urls
    client.head.assert_not_awaited()


def test_unrelated_links_do_not_trigger_requests() -> None:
    urls = [
        "https://example.org/?next=https://b23.tv/AbC123x",
        "https://b23.tv.example.org/AbC123x",
        "https://b23.tv@example.org/AbC123x",
        "https://b23.tv/AbC123x/extra",
        "https://b23.tv/AbC%2f12",
        "https://b23.tv/",
        "ftp://b23.tv/AbC123x",
        "https://live.bilibili.com/123?foo=bar",
        "https://www.bilibili.com/video/av123extra",
        "https://www.bilibili.com/video/BV1GJ411x7h7/comments",
        "https://www.bilibili.com/read/cv123",
    ]
    client = AsyncMock(spec=httpx.AsyncClient)
    assert asyncio.run(BilibiliResolver(client).resolve(urls)) == {}
    client.head.assert_not_awaited()


def test_only_one_head_per_code_and_part_overrides_are_not_cached(caplog) -> None:
    caplog.set_level(logging.DEBUG, logger="adapters.bilibili")

    async def check() -> None:
        handler = AsyncMock(return_value=redirect(f"{VIDEO}/?share_source=copy&p=2"))
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(handler), follow_redirects=True
        ) as client:
            resolver = BilibiliResolver(client)
            with_part = f"{SHORT}?p=3&share_source=copy"
            bare = "b23.tv/AbC123x"
            assert await resolver.resolve([with_part, bare, with_part]) == {
                with_part: f"{VIDEO}?p=3",
                bare: f"{VIDEO}?p=2",
            }
            assert await resolver.resolve([SHORT]) == {SHORT: f"{VIDEO}?p=2"}
        handler.assert_awaited_once()
        request = handler.await_args.args[0]
        assert request.method == "HEAD"
        assert str(request.url) == SHORT

    asyncio.run(check())
    lookups = [r for r in caplog.records if getattr(r, "event", None) == "lookup"]
    assert [r.fields["source"] for r in lookups] == ["redirect", "cache"]
    assert lookups[0].fields["status"] == 302


def test_lookup_failure_includes_status_without_the_url(caplog) -> None:
    client = AsyncMock(spec=httpx.AsyncClient)
    client.head.return_value = httpx.Response(503, headers={"Location": VIDEO})
    assert asyncio.run(BilibiliResolver(client).resolve([SHORT])) == {}
    (failure,) = caplog.records
    assert failure.event == "lookup_failed"
    assert failure.fields["status"] == 503
    assert failure.fields["reason"] == "no_redirect"
    assert SHORT not in str(failure.fields)
    assert VIDEO not in str(failure.fields)


@pytest.mark.parametrize(
    "failure",
    [
        httpx.ReadTimeout("timeout"),
        httpx.ConnectError("offline"),
        httpx.InvalidURL("malformed redirect"),
        httpx.Response(200),
        httpx.Response(302),
        httpx.Response(404, headers={"Location": VIDEO}),
        redirect("https://live.bilibili.com/123"),
        redirect("https://www.bilibili.com.example.org/video/av123"),
        redirect("https://www.bilibili.com/video/av123extra"),
        redirect("www.bilibili.com/video/av123"),
        redirect("https://example.org/?next=" + VIDEO),
        redirect("https://b23.tv/another"),
    ],
)
def test_failures_do_not_mask_other_links_or_get_cached(failure) -> None:
    async def check() -> None:
        handler = AsyncMock(side_effect=[failure, redirect(f"{AV}?tracking=1")])
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            resolver = BilibiliResolver(client)
            assert await resolver.resolve([SHORT, f"{VIDEO}/"]) == {f"{VIDEO}/": VIDEO}
            assert await resolver.resolve([SHORT]) == {SHORT: AV}

    asyncio.run(check())


def test_cache_is_bounded_and_expires(monkeypatch) -> None:
    monkeypatch.setattr(bilibili, "_CACHE_SIZE", 1)
    monkeypatch.setattr(bilibili, "monotonic", lambda: 0)
    client = AsyncMock(spec=httpx.AsyncClient)
    client.head.side_effect = [
        redirect(VIDEO),
        redirect(AV),
        redirect(VIDEO),
        redirect(AV),
    ]
    resolver = BilibiliResolver(client)

    async def check() -> None:
        assert await resolver.resolve([SHORT]) == {SHORT: VIDEO}
        await resolver.resolve(["https://b23.tv/Another"])
        assert await resolver.resolve([SHORT]) == {SHORT: VIDEO}
        monkeypatch.setattr(
            bilibili, "monotonic", lambda: bilibili._CACHE_TTL_SECONDS + 1
        )
        assert await resolver.resolve([SHORT]) == {SHORT: AV}

    asyncio.run(check())
    assert client.head.await_count == 4
