"""GitHub scraper implementation."""

import re
from collections.abc import AsyncIterator
from datetime import datetime, timezone
from typing import List, Optional
from urllib.parse import quote
import httpx
from bs4 import BeautifulSoup

from .base import BaseScraper, FetchResult
from ..common.environment import getenv
from ..models import ContentItem, SourceType, GitHubSourceConfig

class GitHubScraper(BaseScraper):
    """Scraper for GitHub events and releases."""

    def __init__(self, sources: List[GitHubSourceConfig], http_client: httpx.AsyncClient):
        """Initialize GitHub scraper.

        Args:
            sources: List of GitHub source configurations
            http_client: Shared async HTTP client
        """
        super().__init__({"sources": sources}, http_client)
        self.token = getenv("GITHUB_TOKEN")
        self.base_url = "https://api.github.com"

    def _get_headers(self) -> dict:
        """Get request headers with optional authentication.

        Returns:
            dict: HTTP headers
        """
        headers = {
            "Accept": "application/vnd.github.v3+json",
            "User-Agent": "Horizon-Aggregator"
        }
        if self.token:
            headers["Authorization"] = f"token {self.token}"
        return headers

    async def fetch(self, since: datetime) -> FetchResult:
        """Fetch GitHub content items.

        Args:
            since: Only fetch items published after this time

        Returns:
            FetchResult: Items and per-user, repository or chart failures
        """
        result = FetchResult()
        sources = self.config["sources"]

        for source in sources:
            if not source.enabled:
                continue

            if source.type == "user_events" and source.username:
                try:
                    async for items in self._user_event_pages(source, since):
                        result.items.extend(items)
                except Exception as exc:
                    result.fail(source.username, exc)
                else:
                    result.successful += 1
            elif source.type == "repo_releases" and source.owner and source.repo:
                await result.collect(f"{source.owner}/{source.repo}", self._fetch_repo_releases(source, since))
            elif source.type == "trending":
                # Failures are keyed by source. Keep the default chart's existing name.
                period, language, spoken = source.trending_filters()
                label = "trending"
                if period != "daily" or language or spoken:
                    label += f":{period}"
                if language:
                    label += f":lang={quote(language, safe='+#')}"
                if spoken:
                    label += f":spoken={quote(spoken, safe='')}"
                await result.collect(label, self._fetch_trending(source, since))
            else:
                result.fail(source.username or source.repo or source.type, ValueError("Invalid GitHub source configuration"))

        return result

    async def _fetch_trending(
        self,
        source: GitHubSourceConfig,
        since: datetime,
    ) -> List[ContentItem]:
        """Scrape a GitHub Trending chart (https://github.com/trending).

        GitHub has no public Trending API, so the trending page is parsed
        with BeautifulSoup. Optional source filters mirror the filters of
        the Trending page: ``source.since`` selects the chart (daily,
        weekly or monthly, default daily), ``source.language`` the
        programming language (path segment), and ``source.spoken_language``
        the spoken language (``spoken_language_code`` query parameter).
        Item ids are date-scoped so a repository that trends on consecutive
        days re-enters the digest each day. The ``since`` fetch window does
        not apply: the page is a live snapshot.
        """
        period, language, spoken = source.trending_filters()
        url = "https://github.com/trending"
        if language:
            url += "/" + quote(language)
        params = [f"since={period}"]
        if spoken:
            params.append(f"spoken_language_code={quote(spoken)}")
        url += "?" + "&".join(params)
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            ),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        }
        response = await self.client.get(url, headers=headers, follow_redirects=True)
        response.raise_for_status()
        soup = BeautifulSoup(response.text, "html.parser")
        today = datetime.now(timezone.utc).date().isoformat()
        items: List[ContentItem] = []
        articles = soup.select("article.Box-row")
        for article in articles:
            link = article.select_one("h2 a")
            href = (link.get("href") or "").strip() if link else ""
            repo_path = href.strip("/")
            if repo_path.count("/") != 1:
                continue
            owner, _, repo = repo_path.partition("/")
            desc_el = article.select_one("p")
            description = desc_el.get_text(" ", strip=True) if desc_el else ""
            period_el = article.select_one("span.d-inline-block.float-sm-right")
            stars_period_text = period_el.get_text(" ", strip=True) if period_el else ""
            digits = re.sub(r"[^\d]", "", stars_period_text)
            stars_period = int(digits) if digits else None
            stars_el = article.select_one("a[href*=stargazers]")
            stars_total = stars_el.get_text(strip=True) if stars_el else ""
            lang_el = article.select_one("span[itemprop=programmingLanguage]")
            language = lang_el.get_text(strip=True) if lang_el else ""
            content_parts = [
                f"GitHub trending repository ({period}): {owner}/{repo}",
                f"Description: {description}" if description else "",
                f"Programming language: {language}" if language else "",
                f"Total stars: {stars_total}" if stars_total else "",
                stars_period_text,
            ]
            items.append(
                ContentItem(
                    id=self._generate_id("github", "trending", f"{today}:{repo_path}"),
                    source_type=SourceType.GITHUB,
                    title=f"{owner}/{repo}",
                    url=f"https://github.com/{repo_path}",
                    content="\n".join(part for part in content_parts if part) or None,
                    author=owner,
                    published_at=datetime.now(timezone.utc),
                    profile=source.profile,
                    metadata={
                        "stars_period": stars_period,
                        "stars_total": stars_total,
                        "language": language,
                        "trending_period": period,
                        "category": source.category,
                    },
                )
            )
        if not items:
            # This request asks GitHub for English. Only a real empty chart
            # should count as a successful fetch with no repositories.
            heading = soup.select_one("main .blankslate-heading")
            if not articles and heading and re.search(
                r"\b(?:no|don['’]t\s+have\s+any)\s+trending\s+repositories\b",
                heading.get_text(" ", strip=True),
                re.IGNORECASE,
            ):
                return []
            raise ValueError("Invalid GitHub Trending page")
        return items

    async def _user_event_pages(
        self,
        source: GitHubSourceConfig,
        since: datetime,
    ) -> AsyncIterator[list[ContentItem]]:
        """Yield completed pages so a later failure cannot discard earlier events."""
        url = f"{self.base_url}/users/{source.username}/events/public"
        seen_ids: set[str] = set()
        # GitHub's events timeline exposes at most 300 events (100 per page).
        # Keep the same API endpoint and only use Link to decide whether to continue.
        for page in range(1, 4):
            response = await self.client.get(
                url, headers=self._get_headers(), follow_redirects=True,
                params={"per_page": 100, "page": page},
            )
            response.raise_for_status()
            items = []
            has_recent_events = False
            for event in response.json():
                created_at = datetime.fromisoformat(
                    event["created_at"].replace("Z", "+00:00")
                )
                if created_at < since:
                    continue
                # Even untracked event types tell us the page is still in the window.
                has_recent_events = True
                if event["type"] not in {
                    "PushEvent", "CreateEvent", "ReleaseEvent", "PublicEvent", "WatchEvent"
                }:
                    continue
                item = self._parse_event(event, source)
                if item and item.id not in seen_ids:
                    seen_ids.add(item.id)
                    items.append(item)
            yield items
            if not has_recent_events or "next" not in response.links:
                break

    def _parse_event(self, event: dict, source: GitHubSourceConfig) -> Optional[ContentItem]:
        """Parse GitHub event into ContentItem.

        Args:
            event: GitHub event data
            username: GitHub username

        Returns:
            Optional[ContentItem]: Parsed content item or None
        """
        event_type = event["type"]
        event_id = event["id"]
        created_at = datetime.fromisoformat(event["created_at"].replace("Z", "+00:00"))
        username = source.username

        repo_name = event["repo"]["name"]
        repo_url = f"https://github.com/{repo_name}"

        # Generate title and content based on event type
        if event_type == "PushEvent":
            payload = event["payload"]
            # A shared repository URL would merge pushes to distinct commits.
            head = payload.get("head")
            if head and head != "0" * 40:
                repo_url = f"{repo_url}/commit/{head}"
            commits = payload.get("commits") or []
            if commits:
                title = f"{username} pushed {len(commits)} commit(s) to {repo_name}"
                content = "\n".join([c.get("message", "") for c in commits[:3]])
            else:
                # The public Events API no longer sends commits for PushEvent,
                # so don't report "0 commit(s)".
                ref = str(payload.get("ref") or "").removeprefix("refs/heads/")
                title = f"{username} pushed to {repo_name}" + (f" ({ref})" if ref else "")
                content = ""
        elif event_type == "CreateEvent":
            ref_type = event["payload"].get("ref_type", "repository")
            title = f"{username} created {ref_type} in {repo_name}"
            content = event["payload"].get("description", "")
        elif event_type == "ReleaseEvent":
            release = event["payload"].get("release", {})
            title = f"{username} released {release.get('tag_name', '')} in {repo_name}"
            content = release.get("body", "")
            repo_url = release.get("html_url", repo_url)
        elif event_type == "PublicEvent":
            title = f"{username} made {repo_name} public"
            content = ""
        elif event_type == "WatchEvent":
            title = f"{username} starred {repo_name}"
            content = ""
        else:
            return None

        metadata = {
            "event_type": event_type,
            "repo": repo_name,
            "category": source.category,
        }
        if event_type == "WatchEvent" and username:
            metadata["github_starred_by"] = [username]

        return ContentItem(
            id=self._generate_id("github", "event", event_id),
            source_type=SourceType.GITHUB,
            title=title,
            url=repo_url,
            content=content,
            author=username,
            published_at=created_at,
            profile=source.profile,
            metadata=metadata,
        )

    async def _fetch_repo_releases(
        self,
        source: GitHubSourceConfig,
        since: datetime,
    ) -> List[ContentItem]:
        """Fetch releases for a repository.

        Args:
            source: GitHub source configuration
            since: Only fetch releases after this time

        Returns:
            List[ContentItem]: Release content items
        """
        owner, repo = source.owner, source.repo
        url = f"{self.base_url}/repos/{owner}/{repo}/releases"
        items = []

        response = await self.client.get(url, headers=self._get_headers(), follow_redirects=True)
        response.raise_for_status()
        releases = response.json()

        for release in releases:
            # Authenticated listings can include drafts without a publication date.
            if release.get("draft") or not release.get("published_at"):
                continue
            published_at = datetime.fromisoformat(
                release["published_at"].replace("Z", "+00:00")
            )
            if published_at < since:
                continue
            items.append(ContentItem(
                id=self._generate_id("github", "release", str(release["id"])),
                source_type=SourceType.GITHUB,
                title=f"{owner}/{repo} released {release['tag_name']}",
                url=release["html_url"],
                content=release.get("body", ""),
                author=release["author"]["login"],
                published_at=published_at,
                profile=source.profile,
                metadata={
                    "repo": f"{owner}/{repo}",
                    "tag": release["tag_name"],
                    "prerelease": release.get("prerelease", False),
                    "category": source.category,
                },
            ))

        return items
