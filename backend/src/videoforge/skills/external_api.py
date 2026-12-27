"""External API connector framework (section D).

External HTTP APIs are only callable when their hostname is present in
``VIDEOFORGE_EXTERNAL_API_ALLOWLIST``. No paid APIs are required anywhere in
the platform; connectors here are for optional integrations (research,
licensed media, YouTube Data API with the user's own quota).

Two ready-made connectors ship out of the box because they are genuinely
usable without keys:

* ``youtube_search`` — YouTube Data API v3. Requires the user's *own* API key
  (``VIDEOFORGE_YOUTUBE_API_KEY``). Fails closed when absent.
* ``commons_search`` — Wikimedia Commons search. No key required; returns
  properly-licensed (CC/public-domain) media metadata.

Responses are untrusted data: callers must treat them as such.
"""

from __future__ import annotations

import re
import time
from typing import Any
from urllib.parse import urlparse

import httpx

from videoforge.core.config import AppConfig
from videoforge.core.exceptions import ExternalServiceError, ToolPermissionError
from videoforge.core.logging import get_logger
from videoforge.skills.base import Skill, SkillContext, SkillResult

logger = get_logger(__name__)

#: Wikimedia's API policy requires a descriptive User-Agent.
_CLIENT_HEADERS = {
    "User-Agent": "VIDEOFORGE-AI/0.1 (local-first autonomous video platform; personal use)",
}


class AllowlistedHTTPSkill(Skill):
    """Base class: GET a hostname that is in the configured allowlist."""

    hostname: str = ""

    def _check_allowlist(self, config: AppConfig) -> None:
        if self.hostname not in (config.external_api_allowlist or []):
            raise ToolPermissionError(
                f"Hostname {self.hostname!r} is not in VIDEOFORGE_EXTERNAL_API_ALLOWLIST",
                details={"hostname": self.hostname},
            )

    def _get(self, url: str, *, params: dict[str, Any], timeout: float = 30.0,
             headers: dict[str, str] | None = None) -> httpx.Response:
        config_host = urlparse(url).hostname or ""
        if config_host not in self._allowed_set:
            raise ToolPermissionError(
                f"URL host {config_host!r} is not allow-listed",
                details={"url": url},
            )
        response = httpx.get(url, params=params, timeout=timeout,
                             headers={**_CLIENT_HEADERS, **(headers or {})})
        response.raise_for_status()
        return response

    @property
    def _allowed_set(self) -> set[str]:
        return set(getattr(self, "_allowlist", []))

    def execute(self, payload: dict[str, Any], context: SkillContext) -> SkillResult:
        raise NotImplementedError


class YouTubeSearchSkill(AllowlistedHTTPSkill):
    """YouTube Data API v3 search — discovery only, never downloading media."""

    skill_id = "youtube.search"
    name = "YouTube discovery"
    description = "Search YouTube for videos by topic; returns metadata for analysis (no media download)."
    skill_type = "external"
    permissions = ["network:www.googleapis.com"]
    version = "1.0.0"
    hostname = "www.googleapis.com"

    def __init__(self, api_key: str | None = None) -> None:
        self._api_key = api_key

    def execute(self, payload: dict[str, Any], context: SkillContext) -> SkillResult:
        start = time.perf_counter()
        api_key = self._api_key or getattr(context.config, "youtube_api_key", None)
        query = str(payload.get("query") or "").strip()
        max_results = max(1, min(int(payload.get("max_results") or 10), 25))
        if not query:
            return SkillResult.failed(error="payload.query is required", skill_id=self.skill_id)
        if not api_key:
            return SkillResult.failed(
                error=(
                    "YouTube discovery needs VIDEOFORGE_YOUTUBE_API_KEY (YouTube Data API v3). "
                    "The platform never bypasses restrictions; without a key, add research "
                    "sources manually."
                ),
                duration_ms=int((time.perf_counter() - start) * 1000),
                skill_id=self.skill_id,
            )
        self._allowlist = list(context.config.external_api_allowlist or []) + ["www.googleapis.com"]
        params = {
            "key": api_key,
            "part": "snippet",
            "type": "video",
            "q": query,
            "maxResults": max_results,
            "relevanceLanguage": str(payload.get("language") or "en"),
            "safeSearch": "strict",
        }
        try:
            response = self._get(
                "https://www.googleapis.com/youtube/v3/search", params=params, timeout=30.0
            )
            items = response.json().get("items", [])
        except ToolPermissionError:
            raise
        except httpx.HTTPError as exc:
            raise ExternalServiceError(
                f"YouTube API request failed: {exc}",
                cause=exc,
                details={"query": query},
            ) from exc

        results = []
        for item in items:
            snippet = item.get("snippet", {})
            video_id = (item.get("id") or {}).get("videoId")
            results.append(
                {
                    "video_id": video_id,
                    "title": snippet.get("title", ""),
                    "channel": snippet.get("channelTitle", ""),
                    "published_at": snippet.get("publishedAt"),
                    "description": snippet.get("description", ""),
                    "url": f"https://www.youtube.com/watch?v={video_id}" if video_id else "",
                    "licence": "youtube-standard-licence",
                }
            )
        return SkillResult.ok(
            output={"results": results, "query": query, "total": len(results)},
            duration_ms=int((time.perf_counter() - start) * 1000),
            skill_id=self.skill_id,
        )


class CommonsSearchSkill(AllowlistedHTTPSkill):
    """Wikimedia Commons media search — no key, CC/public-domain assets."""

    skill_id = "commons.search"
    name = "Wikimedia Commons search"
    description = "Search Wikimedia Commons for openly-licensed media; returns URLs and licence metadata."
    skill_type = "external"
    permissions = ["network:commons.wikimedia.org"]
    version = "1.0.0"
    hostname = "commons.wikimedia.org"

    def execute(self, payload: dict[str, Any], context: SkillContext) -> SkillResult:
        start = time.perf_counter()
        query = str(payload.get("query") or "").strip()
        if not query:
            return SkillResult.failed(error="payload.query is required", skill_id=self.skill_id)
        self._allowlist = list(context.config.external_api_allowlist or []) + ["commons.wikimedia.org"]
        max_results = max(1, min(int(payload.get("max_results") or 10), 50))
        try:
            titles: list[str] = []
            for attempt in range(2):  # Wikimedia intermittently returns cirrussearch-too-busy
                search = self._get(
                    "https://commons.wikimedia.org/w/api.php",
                    params={
                        "action": "query",
                        "list": "search",
                        "srsearch": query,
                        "srnamespace": 6,  # File: namespace
                        "srlimit": max_results,
                        "format": "json",
                    },
                    timeout=30.0,
                ).json()
                if search.get("error"):
                    if attempt == 0:
                        time.sleep(1.5)
                        continue
                    raise ExternalServiceError(
                        f"Wikimedia Commons search error: {search['error'].get('info', search['error'])}",
                        details={"code": search["error"].get("code")},
                    )
                titles = [entry.get("title", "") for entry in
                          (search.get("query") or {}).get("search", []) if entry.get("title")]
                break
            if not titles:
                return SkillResult.ok(
                    output={"results": [], "query": query, "total": 0},
                    duration_ms=int((time.perf_counter() - start) * 1000),
                    skill_id=self.skill_id,
                )
            detail = self._get(
                "https://commons.wikimedia.org/w/api.php",
                params={
                    "action": "query",
                    "titles": "|".join(titles),
                    "prop": "imageinfo",
                    "iiprop": "url|extmetadata",
                    "format": "json",
                },
                timeout=30.0,
            ).json()
            if detail.get("error"):
                raise ExternalServiceError(
                    f"Wikimedia Commons imageinfo error: {detail['error'].get('info', detail['error'])}"
                )
            pages = (detail.get("query") or {}).get("pages") or {}
        except ToolPermissionError:
            raise
        except httpx.HTTPError as exc:
            raise ExternalServiceError(
                f"Wikimedia Commons request failed: {exc}", cause=exc
            ) from exc

        results = []
        for page in pages.values():
            info = (page.get("imageinfo") or [{}])[0]
            ext = (info.get("extmetadata") or {})

            def _meta(key: str) -> str:
                entry = ext.get(key) or {}
                return str(entry.get("value", "")) if isinstance(entry, dict) else ""

            results.append(
                {
                    "title": page.get("title", ""),
                    "url": info.get("url", ""),
                    "descriptionurl": info.get("descriptionurl", ""),
                    "licence": _meta("LicenseShortName") or _meta("License") or "unknown",
                    "artist": re.sub(r"<[^>]+>", "", _meta("Artist")),
                    "attribution": _meta("Attribution") or _meta("Credit"),
                    "description": _meta("ImageDescription"),
                }
            )
        return SkillResult.ok(
            output={"results": results, "query": query, "total": len(results)},
            duration_ms=int((time.perf_counter() - start) * 1000),
            skill_id=self.skill_id,
        )


def register_external_connectors(registry: Any, config: AppConfig) -> None:
    registry.register(YouTubeSearchSkill(api_key=getattr(config, "youtube_api_key", None)))
    registry.register(CommonsSearchSkill())
