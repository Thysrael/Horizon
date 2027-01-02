"""Zhihu Open Platform hot-list snapshots and keyword searches."""

from datetime import UTC, datetime
from time import time
from typing import Any

import httpx
from pydantic import HttpUrl

from ..common.datetime import ensure_utc
from ..common.environment import getenv
from ..common.html import html_to_text
from ..models import Comment, ContentItem, SourceType, ZhihuSourceConfig, profile_route_key
from .base import BaseScraper, FetchResult
from .social import count_or_zero


API_BASE = "https://developer.zhihu.com/api/v1"


class ZhihuScraper(BaseScraper):
    """Use one request per distinct target, even across multiple profiles."""

    def __init__(self, sources: list[ZhihuSourceConfig], http_client: httpx.AsyncClient):
        super().__init__({"sources": sources}, http_client)

    async def fetch(self, since: datetime) -> FetchResult:
        result = FetchResult()
        targets: dict[tuple[str, str], list[ZhihuSourceConfig]] = {}
        for source in self.config["sources"]:
            if source.enabled:
                target = ("hot_list", "") if source.type == "hot_list" else ("zhihu_search", source.query)
                targets.setdefault(target, []).append(source)
        if not targets:
            return result

        secret = getenv("ZHIHU_ACCESS_SECRET", "").strip()
        if not secret:
            result.fail("credentials", ValueError("Set ZHIHU_ACCESS_SECRET in .env or the environment."))
            return result

        # Quota reporting can lag. Reserve a call locally before each attempt
        # and do not retry a content request that may already have been metered.
        endpoints = sorted({api for api, _ in targets})
        try:
            quota = await self._get("quota", {"APIIDs": ",".join(endpoints)}, secret)
            remaining = {row["APIID"]: int(row["RemainingQuota"]) for row in quota}
        except RuntimeError as exc:
            result.fail("quota", exc)
            return result
        except (KeyError, ValueError, TypeError):
            result.fail("quota", ValueError("Invalid Zhihu quota response; skipped content requests."))
            return result

        since = ensure_utc(since)
        unique = {}
        for (api, query), sources in targets.items():
            label = f"search:{query}" if query else "hot_list"
            if remaining.get(api, 0) <= 0:
                result.fail(label, RuntimeError(f"No confirmed free quota for {api}; skipped request."))
                continue
            remaining[api] -= 1
            limit = max(source.fetch_limit for source in sources)
            params = {"Query": query, "Count": limit} if query else {"Limit": limit}
            try:
                data = await self._get(f"content/{api}", params, secret)
            except RuntimeError as exc:
                result.fail(label, exc)
                continue
            if not isinstance(data, dict) or not isinstance(data.get("Items"), list):
                result.fail(label, ValueError("Invalid Zhihu content listing."))
                continue

            result.successful += 1
            now = datetime.now(UTC)
            for source in sources:
                for rank, row in enumerate(data["Items"][:source.fetch_limit], 1):
                    item = self._parse_item(row, source, rank, since, now)
                    if item:
                        unique.setdefault((item.id, profile_route_key(item.profile)), item)
        result.items = list(unique.values())
        return result

    async def _get(self, path: str, params: dict, secret: str) -> Any:
        try:
            response = await self.client.get(
                f"{API_BASE}/{path}", params=params, follow_redirects=False,
                headers={"Authorization": f"Bearer {secret}", "X-Request-Timestamp": str(int(time()))},
            )
        except (httpx.HTTPError, UnicodeError) as exc:
            raise RuntimeError(f"Zhihu request failed ({type(exc).__name__}).") from None
        if not response.is_success:
            raise RuntimeError(f"Zhihu returned HTTP {response.status_code}.")
        try:
            body = response.json()
        except ValueError:
            raise RuntimeError("Invalid JSON from Zhihu.") from None
        if not isinstance(body, dict) or body.get("Code") not in (0, "0") or "Data" not in body:
            # Never include upstream messages, request headers or response bodies.
            raise RuntimeError("Zhihu rejected the request. Check ZHIHU_ACCESS_SECRET, quota and system time.")
        return body["Data"]

    def _parse_item(
        self, row: dict, source: ZhihuSourceConfig, rank: int, since: datetime, now: datetime,
    ) -> ContentItem | None:
        if not isinstance(row, dict) or not (title := _text(row.get("Title"))):
            return None
        try:
            url = HttpUrl(row.get("Url"))
        except ValueError:
            return None

        if source.type == "hot_list":
            # Like GitHub Trending, the chart is observed now, not published now.
            path = (url.path or "").strip("/")
            return ContentItem(
                id=self._generate_id("zhihu", "hot_list", f"{now.date()}:{url.host}/{path}"),
                source_type=SourceType.ZHIHU, title=title, url=url,
                content=_text(row.get("Summary")) or None,
                published_at=now, fetched_at=now, profile=source.profile,
                metadata={"feed_name": "知乎热榜", "rank": rank, "snapshot": True, "category": source.category},
            )

        votes = count_or_zero(row.get("VoteUpCount"))
        if votes < source.min_votes or not row.get("ContentID"):
            return None
        try:
            published = datetime.fromtimestamp(int(row.get("CreateTime") or row.get("EditTime")), UTC)
        except (ValueError, TypeError, OSError, OverflowError):
            return None
        if published < since:
            return None

        kind = str(row.get("ContentType") or "content").lower()
        comments = []
        entries = row.get("CommentInfoList")
        for entry in entries if isinstance(entries, list) else []:
            if len(comments) >= source.fetch_comments:
                break
            if isinstance(entry, dict) and (text := _text(entry.get("Content"))):
                comments.append(Comment(text=text[:500], source_type=SourceType.ZHIHU))
        return ContentItem(
            id=self._generate_id("zhihu", kind, str(row["ContentID"])),
            source_type=SourceType.ZHIHU, title=title, url=url,
            content=_text(row.get("ContentText")) or None, author=_text(row.get("AuthorName")) or None,
            published_at=published, fetched_at=now, profile=source.profile, comments=comments,
            metadata={
                "source_name": f"search:{source.query}", "query": source.query, "category": source.category,
                "content_type": kind, "score": votes, "num_comments": count_or_zero(row.get("CommentCount")),
            },
        )


def _text(value: object) -> str:
    return html_to_text(value).strip() if isinstance(value, str) else ""
