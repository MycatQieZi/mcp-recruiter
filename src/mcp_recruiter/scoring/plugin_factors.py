"""Scoring factor plugins — extensible custom scoring factors via entry_points."""

from __future__ import annotations

import importlib.metadata
import logging
from typing import Protocol, runtime_checkable

from ..core.models import JobDescription, Resume

logger = logging.getLogger(__name__)

ENTRY_POINT_GROUP = "mcp_recruiter.factors"


@runtime_checkable
class CustomFactor(Protocol):
    """Protocol for custom scoring factors that can be registered as plugins."""

    name: str
    weight: float

    def compute(self, resume: Resume, job: JobDescription) -> float:
        """Compute a score for this factor. Should return a value in 0-1 range."""
        ...


class FactorPluginRegistry:
    """Registry for custom scoring factor plugins.

    Discovers plugins via importlib.metadata.entry_points and allows
    manual registration of built-in or ad-hoc factors.
    """

    def __init__(self) -> None:
        self._plugins: dict[str, CustomFactor] = {}

    def discover_entry_point_plugins(self) -> None:
        """Discover and register plugins via the entry_points mechanism."""
        try:
            eps = importlib.metadata.entry_points()
            # Python 3.12+ returns a SelectableGroups; 3.10/3.11 may return dict
            if hasattr(eps, "select"):
                group_eps = eps.select(group=ENTRY_POINT_GROUP)
            else:
                group_eps = eps.get(ENTRY_POINT_GROUP, [])  # type: ignore[union-attr]

            for ep in group_eps:
                try:
                    factor_cls = ep.load()
                    factor = factor_cls()
                    if isinstance(factor, CustomFactor):
                        self.register(factor.name, factor)
                        logger.debug("Registered plugin factor: %s", factor.name)
                    else:
                        logger.warning(
                            "Entry point %r does not implement CustomFactor, skipping",
                            ep.name,
                        )
                except Exception:
                    logger.warning("Failed to load plugin factor %r", ep.name, exc_info=True)
        except Exception:
            logger.warning("Failed to discover entry point plugins", exc_info=True)

    def register(self, name: str, factor: CustomFactor) -> None:
        """Register a custom factor under the given name."""
        self._plugins[name] = factor

    def get_all(self) -> list[CustomFactor]:
        """Return all registered custom factors."""
        return list(self._plugins.values())

    def compute_plugin_score(self, resume: Resume, job: JobDescription) -> float:
        """Aggregate scores from all registered plugin factors.

        Returns a weighted average in 0-1 range. Returns 0.0 if no plugins registered.
        """
        plugins = self._plugins.values()
        if not plugins:
            return 0.0

        total_weight = sum(p.weight for p in plugins)
        if total_weight <= 0:
            return 0.0

        weighted_sum = sum(p.compute(resume, job) * p.weight for p in plugins)
        raw = weighted_sum / total_weight
        # Clamp to 0-1
        return max(0.0, min(1.0, raw))


# Module-level singleton registry
_global_registry = FactorPluginRegistry()


def get_plugin_registry() -> FactorPluginRegistry:
    """Return the global plugin registry (initialised lazily)."""
    return _global_registry
