"""Search strategy configuration.

Allows users to define search strategies in config files,
controlling which sources are enabled, query templates, and limits.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from ..core.enums import RegistrySource


class SourceConfig(BaseModel):
    """Configuration for a single search source."""

    enabled: bool = True
    query_templates: list[str] = Field(default_factory=list)
    limit: int = 15
    timeout_seconds: float = 30.0


class SearchStrategy(BaseModel):
    """Complete search strategy configuration.

    Defines which sources to use, their settings, and overall search behavior.
    """

    name: str = "default"
    sources: dict[str, SourceConfig] = Field(default_factory=dict)
    max_total_candidates: int = 100
    dedup_strategy: str = "canonical"  # canonical | fuzzy | none
    concurrent_limit: int = 5  # max concurrent requests per source

    def is_source_enabled(self, source: RegistrySource) -> bool:
        """Check if a source is enabled in this strategy."""
        key = source.value
        if key not in self.sources:
            return True  # enabled by default
        return self.sources[key].enabled

    def get_source_config(self, source: RegistrySource) -> SourceConfig:
        """Get config for a specific source, with defaults."""
        key = source.value
        return self.sources.get(key, SourceConfig())

    def get_query_templates(self, source: RegistrySource) -> list[str]:
        """Get query templates for a source."""
        return self.get_source_config(source).query_templates

    def get_limit(self, source: RegistrySource) -> int:
        """Get result limit for a source."""
        return self.get_source_config(source).limit


# Predefined strategies
STRATEGIES: dict[str, dict] = {
    "default": {
        "name": "default",
        "sources": {},
        "max_total_candidates": 100,
    },
    "thorough": {
        "name": "thorough",
        "sources": {
            "github": {"enabled": True, "limit": 30},
            "npm": {"enabled": True, "limit": 20},
            "pypi": {"enabled": True, "limit": 20},
            "web_search": {"enabled": True, "limit": 15},
            "awesome": {"enabled": True, "limit": 10},
            "mcp_hub": {"enabled": True, "limit": 15},
        },
        "max_total_candidates": 200,
    },
    "quick": {
        "name": "quick",
        "sources": {
            "github": {"enabled": True, "limit": 10},
            "npm": {"enabled": False},
            "pypi": {"enabled": False},
            "web_search": {"enabled": False},
            "awesome": {"enabled": False},
            "mcp_hub": {"enabled": True, "limit": 10},
        },
        "max_total_candidates": 30,
    },
    "github_focused": {
        "name": "github_focused",
        "sources": {
            "github": {"enabled": True, "limit": 30},
            "npm": {"enabled": False},
            "pypi": {"enabled": False},
            "web_search": {"enabled": True, "limit": 10},
            "awesome": {"enabled": True, "limit": 10},
            "mcp_hub": {"enabled": False},
        },
        "max_total_candidates": 60,
    },
}


def load_strategy(name: str | None = None) -> SearchStrategy:
    """Load a search strategy by name.

    Args:
        name: Strategy name. If None or not found, returns default.

    Returns:
        SearchStrategy instance
    """
    if name and name in STRATEGIES:
        return SearchStrategy(**STRATEGIES[name])
    return SearchStrategy(**STRATEGIES["default"])


def list_strategies() -> list[str]:
    """Return list of available strategy names."""
    return list(STRATEGIES.keys())
