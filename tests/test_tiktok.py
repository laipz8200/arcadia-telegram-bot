import asyncio

from adapters.tiktok import TikTokResolver


def test_rewrites_shares_and_videos_once_and_drops_only_the_query() -> None:
    expected = {
        "https://vm.tiktok.com/ZAbC123/?_t=abc&_r=1": "https://vm.tiktokfix.com/ZAbC123/",
        "http://VT.TIKTOK.COM/ZyX_123": "http://vt.tiktokfix.com/ZyX_123",
        "//www.tiktok.com/t/Za-Bc/?sender=1#part": "//www.tiktokfix.com/t/Za-Bc/#part",
        "tiktok.com/t/AbC123": "tiktokfix.com/t/AbC123",
        "https://www.tiktok.com/@User.name_1/video/123?share=1#details": (
            "https://www.tiktokfix.com/@User.name_1/video/123#details"
        ),
        "m.tiktok.com/@user/video/42/": "m.tiktokfix.com/@user/video/42/",
        "tiktok.com/@tiktok.com/video/123": "tiktokfix.com/@tiktok.com/video/123",
    }
    resolver = TikTokResolver()

    assert asyncio.run(resolver.resolve(expected)) == expected
    assert asyncio.run(resolver.resolve(expected.values())) == {}


def test_skips_unrelated_hosts_and_unsupported_paths() -> None:
    urls = [
        "https://example.org/?next=https://vm.tiktok.com/AbC123",
        "https://vm.tiktok.com.example.org/AbC123",
        "https://vm.tiktok.com@example.org/AbC123",
        "https://eviltiktok.com/@user/video/123",
        "https://shop.tiktok.com/t/AbC123/",
        "ftp://vt.tiktok.com/AbC123/",
        "https://vm.tiktok.com/?next=AbC123",
        "https://vt.tiktok.com/AbC123/extra",
        "https://vm.tiktok.com/AbC%2F123",
        "https://www.tiktok.com/",
        "https://www.tiktok.com/t/",
        "https://www.tiktok.com/@user",
        "https://www.tiktok.com/@user/live",
        "https://www.tiktok.com/@user/photo/123",
        "https://www.tiktok.com/@user/video/123abc",
        "https://www.tiktok.com/@user/video/123/comments",
    ]

    assert asyncio.run(TikTokResolver().resolve(urls)) == {}
