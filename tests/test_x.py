import asyncio

from adapters.x import XResolver


def test_resolves_only_x_paths_and_keeps_the_original_url_style() -> None:
    expected = {
        "http://WWW.X.COM/A?p=2#part": "http://fixupx.com/A#part",
        "//x.com/a/": "//fixupx.com/a/",
        "x.com/user/x.com?share=1#x.com": "fixupx.com/user/x.com#x.com",
    }
    urls = [*expected, "https://x.com/?next=/a", "https://example.org/x.com/a"]
    resolver = XResolver()

    assert asyncio.run(resolver.resolve(urls)) == expected
    assert asyncio.run(resolver.resolve(expected.values())) == {}
