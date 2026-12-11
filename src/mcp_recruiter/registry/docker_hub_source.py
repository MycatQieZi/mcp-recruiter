"""Docker Hub source — search Docker Hub for MCP-related images."""

from __future__ import annotations

from datetime import datetime
from typing import Any

import httpx

from ..core.enums import RegistrySource
from .base import RawCandidate
from .base import RegistrySource as AbstractRegistrySource


class DockerHubSource(AbstractRegistrySource):
    """Search Docker Hub for MCP-related container images."""

    SEARCH_URL = "https://hub.docker.com/v2/search/repositories/"

    @property
    def source_type(self) -> RegistrySource:
        return RegistrySource.DOCKER_HUB

    async def search(self, query: str, limit: int = 20) -> list[RawCandidate]:
        """Search Docker Hub for images matching the query."""
        candidates: list[RawCandidate] = []

        # Build a search query focused on MCP server images
        search_query = f"mcp server {query}".strip()

        async with httpx.AsyncClient(timeout=30) as client:
            try:
                params = {
                    "q": search_query,
                    "page_size": min(limit, 100),
                    "page": 1,
                }
                resp = await client.get(self.SEARCH_URL, params=params)

                if resp.status_code != 200:
                    return candidates

                data = resp.json()
                results = data.get("results", [])

                for item in results:
                    c = self._build_candidate(item)
                    candidates.append(c)

            except (httpx.HTTPError, ValueError):
                pass

        return candidates[:limit]

    async def fetch_details(self, candidate: RawCandidate) -> dict[str, Any]:
        """Fetch detailed metadata for a Docker Hub image."""
        details: dict[str, Any] = {
            "readme": "",
            "pull_count": 0,
            "star_count": 0,
            "tags": [],
        }

        try:
            async with httpx.AsyncClient(timeout=30) as client:
                # Fetch repository details
                repo_url = f"https://hub.docker.com/v2/repositories/{candidate.identifier}/"
                resp = await client.get(repo_url)
                if resp.status_code == 200:
                    data = resp.json()
                    details["readme"] = data.get("full_description", "") or ""
                    details["pull_count"] = data.get("pull_count", 0)
                    details["star_count"] = data.get("star_count", 0)

                # Fetch tags
                tags_url = f"https://hub.docker.com/v2/repositories/{candidate.identifier}/tags/"
                resp = await client.get(tags_url, params={"page_size": 20})
                if resp.status_code == 200:
                    tags_data = resp.json()
                    details["tags"] = [
                        t.get("name", "") for t in tags_data.get("results", [])
                    ]

        except httpx.HTTPError:
            pass

        return details

    def _build_candidate(self, item: dict) -> RawCandidate:
        """Build a RawCandidate from a Docker Hub search result item."""
        repo_name = item.get("repo_name", "") or item.get("name", "")
        namespace = item.get("repo_owner", "") or item.get("namespace", "")
        if namespace and namespace not in repo_name:
            identifier = f"{namespace}/{repo_name}"
        else:
            identifier = repo_name

        description = item.get("short_description", "") or item.get("description", "") or ""

        last_updated = self._parse_date(item.get("last_updated"))

        star_count = item.get("star_count", 0) or 0
        pull_count = item.get("pull_count", 0) or 0

        return RawCandidate(
            source=RegistrySource.DOCKER_HUB,
            identifier=identifier,
            name=repo_name,
            description=description[:500],
            url=f"https://hub.docker.com/r/{identifier}",
            stars=star_count,
            language="Docker",
            topics=self._extract_topics(item),
            last_updated=last_updated,
            raw_data={**item, "pull_count": pull_count},
        )

    @staticmethod
    def _parse_date(date_str: str | None) -> datetime | None:
        """Parse an ISO date string from Docker Hub API."""
        if not date_str:
            return None
        try:
            return datetime.fromisoformat(date_str.replace("Z", "+00:00")).replace(tzinfo=None)
        except (ValueError, TypeError):
            return None

    @staticmethod
    def _extract_topics(item: dict) -> list[str]:
        """Extract topics/categories from Docker Hub result."""
        # Docker Hub doesn't have topics like GitHub; use available metadata
        topics: list[str] = []
        if item.get("repository_type"):
            topics.append(item["repository_type"])
        return topics

    def rate_limit_info(self) -> dict[str, Any]:
        return {"note": "Docker Hub has rate limits for unauthenticated requests (100 req/6h)"}
