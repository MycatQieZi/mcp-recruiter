"""Custom source plugin support.

Allows users to register custom RegistrySource implementations
via entry_points or programmatic registration.
"""

from __future__ import annotations

import importlib.metadata
from typing import Protocol, runtime_checkable

from ..core.enums import RegistrySource

# Entry point group for custom sources
ENTRY_POINT_GROUP = "mcp_recruiter.sources"


@runtime_checkable
class CustomSourceProtocol(Protocol):
    """Protocol that custom sources must implement."""

    async def search(self, query: str, limit: int = 15) -> list:
        """Search for candidates matching the query."""
        ...

    @property
    def source_type(self) -> RegistrySource:
        """Return the source type enum value."""
        ...


class CustomSourceRegistry:
    """Registry for custom candidate sources.

    Custom sources can be registered programmatically or discovered
    via entry_points.
    """

    def __init__(self) -> None:
        self._sources: dict[str, CustomSourceProtocol] = {}
        self._discovered = False

    def register(self, name: str, source: CustomSourceProtocol) -> None:
        """Register a custom source.

        Args:
            name: Unique name for this source
            source: Source instance implementing CustomSourceProtocol
        """
        self._sources[name] = source

    def unregister(self, name: str) -> None:
        """Remove a registered source."""
        self._sources.pop(name, None)

    def get(self, name: str) -> CustomSourceProtocol | None:
        """Get a registered source by name."""
        self._ensure_discovered()
        return self._sources.get(name)

    def list_sources(self) -> list[str]:
        """List all registered source names."""
        self._ensure_discovered()
        return list(self._sources.keys())

    def get_all(self) -> dict[str, CustomSourceProtocol]:
        """Get all registered sources."""
        self._ensure_discovered()
        return dict(self._sources)

    def _ensure_discovered(self) -> None:
        """Discover entry_point sources on first access."""
        if self._discovered:
            return
        self._discovered = True
        try:
            eps = importlib.metadata.entry_points()
            if hasattr(eps, "select"):
                # Python 3.12+
                source_eps = eps.select(group=ENTRY_POINT_GROUP)
            else:
                source_eps = eps.get(ENTRY_POINT_GROUP, [])

            for ep in source_eps:
                try:
                    source_cls = ep.load()
                    instance = source_cls()
                    if isinstance(instance, CustomSourceProtocol):
                        self._sources[ep.name] = instance
                except Exception:
                    pass  # Skip broken plugins
        except Exception:
            pass  # entry_points not available


# Global registry instance
_global_registry = CustomSourceRegistry()


def get_registry() -> CustomSourceRegistry:
    """Get the global custom source registry."""
    return _global_registry


def register_source(name: str, source: CustomSourceProtocol) -> None:
    """Register a custom source in the global registry."""
    get_registry().register(name, source)


def discover_sources() -> dict[str, CustomSourceProtocol]:
    """Discover and return all registered custom sources."""
    return get_registry().get_all()
