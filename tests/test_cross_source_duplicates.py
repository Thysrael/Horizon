import asyncio
from datetime import datetime, timezone

import httpx
import pytest

from src.models import Comment, ContentItem, RSSSourceConfig, SourceType
from src.processing.content import render_comments
from src.processing.deduplication import merge_cross_source_duplicates as merge
from src.scrapers.base import URL_IS_FALLBACK_KEY
from src.scrapers.rss import RSSScraper


NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def item(
    item_id: str,
    url: str,
    *,
    source_type: SourceType = SourceType.RSS,
    content: str | None = None,
    comments: list[Comment] | None = None,
    metadata: dict | None = None,
    profile: str | list[str] | None = None,
) -> ContentItem:
    return ContentItem(
        id=item_id,
        source_type=source_type,
        title=item_id,
        url=url,
        content=content,
        comments=comments or [],
        published_at=NOW,
        metadata=metadata or {},
        profile=profile,
    )


def test_normalizes_host_case_default_ports_path_trailing_slash_and_fragment() -> None:
    items = [
        item("one", "https://EXAMPLE.com:443/story/#first"),
        item("two", "https://example.com/story#second", source_type=SourceType.REDDIT),
    ]

    result = merge(items)

    assert len(result) == 1
    assert result[0].metadata["merged_sources"] == ["rss", "reddit"]


@pytest.mark.parametrize("link", [
    "https://x.com/dev_1/status/42/?utm_source=rss#post",
    "https://x.com/Dev_1/status/42",
    "https://twitter.com/DEV_1/status/42",
    "https://www.twitter.com/Dev_1/status/42",
    "https://mobile.twitter.com/dev_1/status/42",
    "https://www.x.com/dev_1/status/42?s=20",
    "https://mobile.x.com/Dev_1/status/42?s=46&t=abc123_XYZ",
    "https://x.com/dev_1/status/42?S=20&T=abc123#post",
])
def test_twitter_and_x_status_links_merge_without_rewriting_the_link(link):
    tweet = item(
        "tweet", "https://twitter.com/Dev_1/status/42",
        source_type=SourceType.TWITTER, content="Release announcement",
    )
    feed = item("feed", link)

    merged, = merge([tweet, feed])

    assert merged.url == tweet.url
    assert merged.metadata["merged_sources"] == ["twitter", "rss"]


def test_twitter_and_x_status_links_strip_share_tracking_but_keep_other_params():
    base = item("base", "https://x.com/Dev_1/status/42")
    with_lang = item("lang", "https://twitter.com/dev_1/status/42?lang=en", content="Localized post")
    tracked_lang = item(
        "tracked-lang",
        "https://mobile.x.com/DEV_1/status/42?s=46&lang=en&t=abc123",
        source_type=SourceType.HACKERNEWS,
    )

    result = merge([base, with_lang, tracked_lang])

    assert len(result) == 2
    assert result[0].id == "base"
    assert result[1].url == with_lang.url
    assert result[1].metadata["merged_sources"] == ["rss", "hackernews"]


def test_other_twitter_and_x_urls_stay_separate():
    urls = [
        "https://twitter.com/dev_1/status/42",
        "http://x.com/dev_1/status/42",
        "https://x.com/dev_1/status/43",
        "https://x.com/dev_2/status/42",
        "https://x.com/dev_1/status/42?lang=en",
        "https://x.com/dev_1/status/42?search=1&topic=ai",
        "https://api.x.com/dev_1/status/42",
        "https://x.com/dev_1?s=20",
        "https://mobile.twitter.com/dev_1",
        "https://mobile.twitter.com:8443/dev_1/status/42",
        "https://www.x.com:8443/dev_1/status/42",
        "https://x.com/dev_1/status/42/photo/1?s=20",
    ]
    for host in ("twitter.com", "x.com"):
        for path in ("/dev_1", "/dev_1/status/draft", "/dev_1/status/42/photo/1", ":8443/dev_1/status/42"):
            urls.append(f"https://{host}{path}")
    assert len(merge([item(str(i), url) for i, url in enumerate(urls)])) == len(urls)


@pytest.mark.parametrize(
    ("identifier", "suffix"),
    [("2409.06203", ""), ("2008.02307", ".pdf"), ("0704.0001v2", ""), ("hep-ex/0307015v1", ".pdf")],
)
def test_arxiv_abstract_and_pdf_merge_without_rewriting_the_link(identifier, suffix):
    abstract = item("feed", f"https://arxiv.org/abs/{identifier}")
    pdf = item(
        "post", f"https://arxiv.org/pdf/{identifier}{suffix}?utm_source=hn#page=2",
        source_type=SourceType.HACKERNEWS, content="Discussion of the paper",
    )

    merged, = merge([abstract, pdf])

    assert merged.url == pdf.url
    assert merged.metadata["merged_sources"] == ["rss", "hackernews"]


def test_arxiv_html_section_merges_with_the_same_abstract_and_pdf_version():
    abstract = item("feed", "https://arxiv.org/abs/2409.06203v1")
    pdf = item("paper", "https://arxiv.org/pdf/2409.06203v1")
    html = item(
        "post", "https://arxiv.org/html/2409.06203v1#S1",
        source_type=SourceType.HACKERNEWS, content="Discussion of the paper",
    )

    merged, = merge([abstract, pdf, html])

    assert merged.url == html.url
    assert merged.metadata["merged_sources"] == ["rss", "hackernews"]


def test_arxiv_distinct_versions_and_unrelated_paths_stay_separate():
    urls = [
        "https://arxiv.org/abs/2409.06203",
        "https://arxiv.org/pdf/2409.06203v1",
        "https://arxiv.org/pdf/2409.06203v2",
        "https://arxiv.org/html/2409.06203v3",
        "https://arxiv.org/html/2409.06203.pdf",
        "https://arxiv.org/html/2409.06203?edition=web",
        "https://arxiv.org:8443/html/2409.06203",
        "https://example.org/html/2409.06203",
        "https://arxiv.org/pdf/2409.06203?edition=print",
        "https://arxiv.org:8443/abs/2409.06203",
        "https://arxiv.org:8443/pdf/2409.06203",
        "https://arxiv.org/abs/manual",
        "https://arxiv.org/pdf/manual.pdf",
        "https://example.org/abs/2409.06203",
        "https://example.org/pdf/2409.06203",
    ]
    assert len(merge([item(str(i), url) for i, url in enumerate(urls)])) == len(urls)


@pytest.mark.parametrize("link", [
    "https://youtu.be/dQw4w9WgXcQ",
    "https://youtu.be/dQw4w9WgXcQ?si=abcDEF123&t=42",
    "https://youtube.com/watch?v=dQw4w9WgXcQ",
    "https://m.youtube.com/watch?feature=shared&v=dQw4w9WgXcQ",
    "https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=1m30s#comments",
    "https://www.youtube.com/shorts/dQw4w9WgXcQ?feature=share",
    "https://youtube.com/live/dQw4w9WgXcQ?si=abcDEF123",
])
def test_links_to_one_youtube_video_merge_without_rewriting_the_link(link):
    video = item("feed", "https://www.youtube.com/watch?v=dQw4w9WgXcQ")
    post = item("post", link, source_type=SourceType.HACKERNEWS, content="Discussion of the video")

    merged, = merge([video, post])

    assert merged.url == post.url
    assert merged.metadata["merged_sources"] == ["rss", "hackernews"]


def test_youtube_video_opened_in_a_playlist_merges_only_with_the_same_playlist():
    links = [
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PLone",
        "https://youtu.be/dQw4w9WgXcQ?list=PLone&si=abcDEF123",
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PLtwo",
        "https://www.youtube.com/playlist?list=PLone",
    ]
    assert [str(entry.url) for entry in merge([item(link, link) for link in links])] == [
        links[0], links[1], links[3], links[4],
    ]


def test_other_youtube_links_stay_separate():
    urls = [
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        "http://youtu.be/dQw4w9WgXcQ",
        "https://youtu.be:8443/dQw4w9WgXcQ",
        # IDs are case-sensitive and have exactly 11 characters.
        "https://youtu.be/dQw4w9WgXcq",
        "https://youtu.be/dQw4w9WgXc",
        "https://www.youtube.com/watch?v=dQw4w9WgXc",
        "https://youtu.be/dQw4w9WgXcQQ",
        "https://www.youtube.com/watch?v=dQw4w9WgXcQQ",
        "https://youtu.be/dQw4w9WgXc%20",
        "https://youtu.be/dQw4w9WgXcQ/extra",
        "https://www.youtube.com/watch",
        "https://youtu.be/",
        # Two IDs in one link do not say which video is meant.
        "https://youtu.be/dQw4w9WgXcQ?v=9bZkp7q19f0",
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ&v=9bZkp7q19f0",
        # These 11 characters are page names, not IDs.
        "https://www.youtube.com/embed/videoseries?list=PLone",
        "https://www.youtube.com/embed/live_stream?channel=UCone",
        "https://www.youtube.com/channel/UCone",
        "https://www.youtube.com/@dQw4w9WgXcQ",
        "https://www.youtube.com/dQw4w9WgXcQ",
        "https://www.youtube.com/shorts",
        "https://example.org/watch?v=dQw4w9WgXcQ",
    ]
    assert len(merge([item(str(i), url) for i, url in enumerate(urls)])) == len(urls)


def test_preserves_scheme_and_non_default_port_distinctions() -> None:
    items = [
        item("https", "https://example.com/story"),
        item("http", "http://example.com/story"),
        item("custom-port", "https://example.com:8443/story"),
    ]

    result = merge(items)

    assert [merged.id for merged in result] == ["https", "http", "custom-port"]


def test_preserves_meaningful_query_parameters_and_their_order() -> None:
    items = [
        item("page-one", "https://example.com/story?page=1&sort=new"),
        item("page-two", "https://example.com/story?page=2&sort=new"),
        item("reordered", "https://example.com/story?sort=new&page=1"),
    ]

    result = merge(items)

    assert [merged.id for merged in result] == ["page-one", "page-two", "reordered"]


def test_removes_only_common_tracking_parameters() -> None:
    items = [
        item(
            "tracked",
            "https://example.com/story?id=42&utm_source=newsletter&fbclid=abc&GCLID=xyz",
        ),
        item("clean", "https://example.com/story?id=42", source_type=SourceType.REDDIT),
        item("meaningful", "https://example.com/story?id=42&source=newsletter"),
    ]

    result = merge(items)

    assert len(result) == 2
    assert result[0].metadata["merged_sources"] == ["rss", "reddit"]
    assert result[1].id == "meaningful"


@pytest.mark.parametrize("link, tracking", [
    ("https://www.bbc.co.uk/news/articles/cr622xg3x9z9o", "at_medium=RSS&at_campaign=rss"),
    ("https://www.dw.com/en/a-80324155", "maca=en-rss-en-all-1573-xml-mrss"),
    ("https://www.heise.de/-11100000", "wt_mc=rss.red.ho.ho.atom.beitrag.beitrag"),
    ("https://www.aljazeera.com/news/story", "traffic_source=rss"),
    ("https://www.nytimes.com/2026/12/30/technology/story.html", "unlocked_article_code=1.YVE.urxw&smid=nytcore-ios-share"),
])
def test_merges_feed_links_that_carry_publisher_tracking(link, tracking) -> None:
    merged, = merge([item("feed", f"{link}?{tracking}"), item("hn", link, source_type=SourceType.HACKERNEWS)])

    assert merged.metadata["merged_sources"] == ["rss", "hackernews"]
    assert str(merged.url) == f"{link}?{tracking}"


@pytest.mark.parametrize("link", [
    "https://example.org/story?smid=",
    "https://notdw.com/story?maca=",
])
def test_keeps_publisher_parameters_on_other_sites(link) -> None:
    assert len(merge([item("one", f"{link}1"), item("two", f"{link}2")])) == 2


@pytest.mark.parametrize("score", [0, None])
def test_merge_preserves_richest_content_and_combines_metadata(score) -> None:
    url = "https://example.com/story"
    hn = item("short", url, source_type=SourceType.HACKERNEWS, content="short",
              metadata={"score": 123, "category": "tech", "descendants": 20})
    reddit = item("rich", url, source_type=SourceType.REDDIT, content="the richer primary content",
                  metadata={"score": score, "category": None, "comments": 4})
    for pair in ([hn, reddit], [reddit, hn]):
        primary, = merge(pair)
        assert primary.id == "rich"
        assert primary.content == "the richer primary content\n\n--- From hackernews ---\nshort"
        assert primary.metadata == {
            "comments": 4, "score": score, "category": "tech", "descendants": 20,
            "merged_sources": [entry.source_type.value for entry in pair],
        }


def test_same_source_only_fills_missing_values():
    url = "https://example.com/story"
    primary = item("a", url, source_type=SourceType.REDDIT, metadata={"score": 0, "is_self": False})
    other = item("b", url, source_type=SourceType.REDDIT, metadata={"score": 12, "is_self": True})
    merged, = merge([primary, other])
    assert merged.metadata["score"] == 0
    assert merged.metadata["is_self"] is False


def test_later_winner_keeps_an_isolated_copy_of_borrowed_fields() -> None:
    url = "https://example.com/story"
    discussion = item(
        "discussion", url, source_type=SourceType.REDDIT,
        comments=[Comment(text="hello", author="reader")],
        metadata={"thread": {"tags": ["release"]}, "score": 42},
    )
    article = item("article", url, content="Longer article body")

    result, = merge([discussion, article])

    assert result.id == "article"
    assert result.metadata["merged_sources"] == ["reddit", "rss"]
    assert "score" not in result.metadata
    result.metadata["thread"]["tags"].append("new")
    result.comments[0].text = "edited"
    assert discussion.metadata["thread"]["tags"] == ["release"]
    assert discussion.comments[0].text == "hello"
    assert not article.comments and not article.metadata


def test_returns_deep_copies_without_mutation_and_is_idempotent() -> None:
    singleton = item("single", "https://single.example/item", metadata={"nested": {"value": 1}})
    duplicate = item(
        "duplicate",
        "https://example.com/item",
        content="duplicate content",
        metadata={"nested": {"value": 2}},
    )
    primary = item(
        "primary",
        "https://example.com/item/",
        source_type=SourceType.REDDIT,
        content="primary content is longer",
        metadata={"discussion": {"count": 3}},
    )
    inputs = [singleton, duplicate, primary]
    before = [original.model_dump() for original in inputs]

    first = merge(inputs)
    first_before = [merged.model_dump() for merged in first]
    second = merge(first)

    assert [original.model_dump() for original in inputs] == before
    assert [merged.model_dump() for merged in first] == first_before
    assert second == first
    assert first[0] is not singleton
    assert first[0].metadata is not singleton.metadata
    assert first[0].metadata["nested"] is not singleton.metadata["nested"]
    assert first[1] is not primary
    assert first[1].metadata["nested"] is not duplicate.metadata["nested"]


def test_candidate_profile_routes_are_hashable_and_preserve_route_distinctions() -> None:
    items = [
        item(
            "candidate-one",
            "https://example.com/story",
            profile=["tech-news", "finance-news"],
        ),
        item(
            "candidate-two",
            "https://example.com/story/",
            source_type=SourceType.TELEGRAM,
            profile=["tech-news", "finance-news"],
        ),
        item(
            "different-order",
            "https://example.com/story",
            profile=["finance-news", "tech-news"],
        ),
    ]

    result = merge(items)

    assert len(result) == 2
    assert result[0].metadata["merged_sources"] == ["rss", "telegram"]
    assert result[1].id == "different-order"


def test_merge_keeps_duplicate_source_text_out_of_primary_comments() -> None:
    hn_comment = Comment(
        text="a long discussion about the story",
        author="a",
        source_type=SourceType.HACKERNEWS,
    )
    reddit_comment = Comment(
        text="ok",
        author="b",
        score=2,
        source_type=SourceType.REDDIT,
    )
    items = [
        item(
            "discussion",
            "https://example.com/story",
            source_type=SourceType.HACKERNEWS,
            comments=[hn_comment],
        ),
        item("feed", "https://example.com/story", content="article text"),
        item(
            "thread",
            "https://example.com/story",
            source_type=SourceType.REDDIT,
            content="self text",
            comments=[reddit_comment],
        ),
    ]

    result = merge(items)[0]

    assert result.id == "discussion"
    assert result.content == "--- From rss ---\narticle text\n\n--- From reddit ---\nself text"
    assert result.comments == [hn_comment, reddit_comment]
    assert "a long discussion about the story" not in (result.content or "")
    assert "ok" not in (result.content or "")
    assert render_comments(result.comments, result.source_type) == (
        "[a]: a long discussion about the story\n\n"
        "--- From reddit ---\n"
        "[b (2 pts)]: ok"
    )


def test_primary_richness_counts_body_text_and_comment_text() -> None:
    announcement = item(
        "announcement",
        "https://example.com/story",
        content="tiny",
        comments=[
            Comment(text="x" * 100, author="reader", source_type=SourceType.HACKERNEWS)
        ],
        source_type=SourceType.HACKERNEWS,
    )
    article = item(
        "article",
        "https://example.com/story",
        content="a" * 50,
        source_type=SourceType.RSS,
    )

    result = merge([announcement, article])

    assert len(result) == 1
    assert result[0].id == "announcement"
    assert result[0].content == "tiny\n\n--- From rss ---\n" + "a" * 50
    assert result[0].comments == announcement.comments


def test_merge_with_typed_comments_is_idempotent_and_does_not_mutate_inputs() -> None:
    comment = Comment(
        text="A community reply",
        author="reader",
        source_type=SourceType.HACKERNEWS,
    )
    inputs = [
        item("feed", "https://example.com/story", content="article text"),
        item(
            "discussion",
            "https://example.com/story",
            source_type=SourceType.HACKERNEWS,
            content="story text",
            comments=[comment],
        ),
    ]
    before = [original.model_dump() for original in inputs]

    first = merge(inputs)
    second = merge(first)

    assert [original.model_dump() for original in inputs] == before
    assert second == first
    assert len(first) == 1
    assert len(first[0].comments) == 1
    assert first[0].comments[0] is not comment
    assert first[0].comments[0] == comment


def test_items_with_fallback_urls_are_never_merged() -> None:
    feed_url = "https://example.com/feed"
    items = [
        item("first", feed_url, metadata={URL_IS_FALLBACK_KEY: True}),
        item("second", feed_url, metadata={URL_IS_FALLBACK_KEY: True}),
        item("real", feed_url),
        item("twin", feed_url, metadata={URL_IS_FALLBACK_KEY: True}),
        item("twin", feed_url, metadata={URL_IS_FALLBACK_KEY: True}),
    ]

    result = merge(items)

    assert [merged.id for merged in result] == ["first", "second", "real", "twin", "twin"]
    assert [merged.id for merged in merge(result)] == [merged.id for merged in result]


async def _fetch_rss(entries, *, homepage="", base="", headers=None):
    items = "".join(
        f"<item><title>{title}</title>{fields}"
        "<pubDate>Fri, 24 Apr 2026 12:00:00 GMT</pubDate></item>"
        for title, fields in entries.items()
    )
    feed = f"<rss version='2.0'><channel{base}><title>News</title>{homepage}{items}</channel></rss>"
    source = RSSSourceConfig(name="News", url="https://example.org/daily/feed.xml")
    transport = httpx.MockTransport(lambda _: httpx.Response(200, text=feed, headers=headers))
    async with httpx.AsyncClient(transport=transport) as client:
        return (await RSSScraper([source], client).fetch(NOW)).items


def test_linkless_rss_entries_stay_separate_through_the_merge() -> None:
    entries = {
        "First note": "<guid isPermaLink='false'>a</guid>",
        "Second note": "<guid isPermaLink='false'>b</guid>",
        "Third note": "",
        "Fourth note": "",
    }
    merged = merge(asyncio.run(_fetch_rss(entries)))
    assert [entry.title for entry in merged] == list(entries)
    assert len({entry.id for entry in merged}) == 4


def _releases(links):
    return {
        title: f"<link>{link}</link><guid isPermaLink='false'>{title}</guid>"
        for title, link in links.items()
    }


@pytest.mark.parametrize("homepage, titles", [
    ("http://kernel.org", ["6.12", "6.6", "6.1"]),
    ("http://[broken", ["6.12", "6.1"]),
])
def test_rss_entries_linking_to_the_homepage_stay_separate(homepage, titles) -> None:
    root = "https://www.kernel.org/"
    entries = _releases({"6.12": root, "6.6": root, "6.1": root + "news", "6.1 again": root + "news"})
    items = asyncio.run(_fetch_rss(entries, homepage=f"<link>{homepage}</link>"))
    assert [entry.title for entry in merge(items)] == titles


def test_tracked_rss_homepage_preserves_releases_but_articles_still_merge():
    root = "https://www.bbc.com/"
    links = {
        "First": root + "?utm_source=feed",
        "Second": root + "?UTM_medium=rss",
        "Story": root + "?id=42&amp;utm_source=feed",
        "Same story": root + "?id=42",
    }
    items = asyncio.run(_fetch_rss(
        _releases(links), homepage="<link>http://bbc.com?at_campaign=rss</link>",
    ))
    assert [str(i.url) for i in items] == [url.replace("&amp;", "&") for url in links.values()]
    assert items[0].id != items[1].id
    assert [i.title for i in merge(items)] == ["First", "Second", "Story"]


@pytest.mark.parametrize("base,headers", [
    (' xml:base="../archive/"', {}),
    ("", {"Content-Location": "../archive/feed.xml"}),
])
def test_relative_feed_homepage_does_not_merge_distinct_releases(base, headers) -> None:
    entries = _releases({"6.12": "releases", "6.6": "releases"})
    items = asyncio.run(_fetch_rss(entries, homepage="<link>releases</link>", base=base, headers=headers))
    assert [str(entry.url) for entry in items] == ["https://example.org/archive/releases"] * 2
    assert [entry.title for entry in merge(items)] == ["6.12", "6.6"]
