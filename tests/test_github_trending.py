import asyncio
from datetime import datetime, timezone

import httpx

from src.models import GitHubSourceConfig
from src.scrapers.github import GitHubScraper

TRENDING_HTML = """
<html><body>
<article class="Box-row">
  <h2 class="h3 lh-condensed">
    <a href="/Thysrael/Horizon">Thysrael /Horizon</a>
  </h2>
  <p class="col-9 color-fg-muted my-1 pr-4">Your own AI-powered news radar.</p>
  <div class="f6 color-fg-muted mt-2">
    <span itemprop="programmingLanguage">Python</span>
    <a href="/Thysrael/Horizon/stargazers" class="m-2 Link--muted">17,976</a>
    <span class="d-inline-block float-sm-right">1,026 stars today</span>
  </div>
</article>
<article class="Box-row">
  <h2 class="h3 lh-condensed">
    <a href="/justone">no-slash</a>
  </h2>
  <p>Skipped: href without owner/repo.</p>
</article>
<article class="Box-row">
  <p>Skipped: no repository link.</p>
</article>
</body></html>
"""


def _fetch_trending():
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(
            lambda _: httpx.Response(200, text=TRENDING_HTML)
        )) as client:
            source = GitHubSourceConfig(type="trending")
            scraper = GitHubScraper([source], client)
            return await scraper.fetch(datetime(2026, 12, 25, tzinfo=timezone.utc))

    return asyncio.run(run())


def test_trending_item_is_parsed():
    result = _fetch_trending()

    assert result.status == "success"
    [item] = result.items
    assert item.title == "Thysrael/Horizon"
    assert str(item.url) == "https://github.com/Thysrael/Horizon"
    assert item.author == "Thysrael"
    # IDs are date-scoped so a repository trending on consecutive days
    # re-enters the digest instead of being deduplicated away.
    assert item.id.startswith("github:trending:")
    assert item.id.endswith(":Thysrael/Horizon")
    assert "Your own AI-powered news radar." in item.content
    assert "Python" in item.content
    assert "17,976" in item.content
    assert "1,026 stars today" in item.content
    assert item.metadata["language"] == "Python"
    assert item.metadata["stars_total"] == "17,976"
    assert item.metadata["stars_today"] == "1,026 stars today"
    assert item.metadata["trending_period"] == "daily"


def test_trending_skips_malformed_articles():
    # The fixture contains two malformed articles (href without owner/repo,
    # missing repository link); only the well-formed one is collected.
    result = _fetch_trending()

    assert len(result.items) == 1
    assert result.items[0].title == "Thysrael/Horizon"
