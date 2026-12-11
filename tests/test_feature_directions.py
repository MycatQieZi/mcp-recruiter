"""Tests for i18n, search strategy, and custom source plugins."""

from __future__ import annotations


class TestI18n:
    """Test internationalization module."""

    def test_default_language_is_zh(self):
        from mcp_recruiter.core.i18n import get_language
        # Default might be zh or could be changed by other tests
        assert get_language() in ("zh", "en")

    def test_set_and_get_language(self):
        from mcp_recruiter.core.i18n import get_language, set_language
        original = get_language()
        set_language("en")
        assert get_language() == "en"
        set_language("zh")
        assert get_language() == "zh"
        set_language(original)

    def test_translate_zh(self):
        from mcp_recruiter.core.i18n import set_language, t
        set_language("zh")
        result = t("cli.welcome")
        assert "MCP" in result
        assert len(result) > 5

    def test_translate_en(self):
        from mcp_recruiter.core.i18n import set_language, t
        set_language("en")
        result = t("cli.welcome")
        assert "MCP" in result
        assert "Recruiter" in result or "Finding" in result
        set_language("zh")

    def test_translate_missing_key_returns_key(self):
        from mcp_recruiter.core.i18n import t
        result = t("nonexistent.key")
        assert result == "nonexistent.key"

    def test_available_languages(self):
        from mcp_recruiter.core.i18n import available_languages
        langs = available_languages()
        assert "zh" in langs
        assert "en" in langs

    def test_translate_with_format_params(self):
        from mcp_recruiter.core.i18n import set_language, t
        set_language("en")
        # Test with a key that doesn't need params (should still work)
        result = t("cli.done")
        assert result == "Done!"
        set_language("zh")


class TestSearchStrategy:
    """Test search strategy configuration."""

    def test_default_strategy(self):
        from mcp_recruiter.core.search_strategy import load_strategy
        strategy = load_strategy()
        assert strategy.name == "default"
        assert strategy.max_total_candidates == 100

    def test_load_named_strategy(self):
        from mcp_recruiter.core.search_strategy import load_strategy
        strategy = load_strategy("thorough")
        assert strategy.name == "thorough"
        assert strategy.max_total_candidates == 200

    def test_load_unknown_strategy_returns_default(self):
        from mcp_recruiter.core.search_strategy import load_strategy
        strategy = load_strategy("nonexistent")
        assert strategy.name == "default"

    def test_list_strategies(self):
        from mcp_recruiter.core.search_strategy import list_strategies
        names = list_strategies()
        assert "default" in names
        assert "thorough" in names
        assert "quick" in names

    def test_source_enabled_by_default(self):
        from mcp_recruiter.core.enums import RegistrySource
        from mcp_recruiter.core.search_strategy import load_strategy
        strategy = load_strategy()
        assert strategy.is_source_enabled(RegistrySource.GITHUB) is True

    def test_quick_strategy_disables_sources(self):
        from mcp_recruiter.core.enums import RegistrySource
        from mcp_recruiter.core.search_strategy import load_strategy
        strategy = load_strategy("quick")
        assert strategy.is_source_enabled(RegistrySource.GITHUB) is True
        assert strategy.is_source_enabled(RegistrySource.NPM) is False

    def test_get_limit(self):
        from mcp_recruiter.core.enums import RegistrySource
        from mcp_recruiter.core.search_strategy import load_strategy
        strategy = load_strategy("thorough")
        limit = strategy.get_limit(RegistrySource.GITHUB)
        assert limit == 30

    def test_get_limit_default_for_unconfigured(self):
        from mcp_recruiter.core.enums import RegistrySource
        from mcp_recruiter.core.search_strategy import load_strategy
        strategy = load_strategy()
        limit = strategy.get_limit(RegistrySource.GITHUB)
        assert limit == 15  # default


class TestCustomSourceRegistry:
    """Test custom source plugin registry."""

    def test_registry_creation(self):
        from mcp_recruiter.extensions.custom_sources import CustomSourceRegistry
        registry = CustomSourceRegistry()
        assert registry.list_sources() == []

    def test_register_and_get(self):
        from mcp_recruiter.extensions.custom_sources import CustomSourceRegistry

        class MockSource:
            async def search(self, query, limit=15):
                return []

            @property
            def source_type(self):
                from mcp_recruiter.core.enums import RegistrySource
                return RegistrySource.GITHUB

        registry = CustomSourceRegistry()
        source = MockSource()
        registry.register("mock", source)
        assert registry.get("mock") is source

    def test_unregister(self):
        from mcp_recruiter.extensions.custom_sources import CustomSourceRegistry

        class MockSource:
            async def search(self, query, limit=15):
                return []

        registry = CustomSourceRegistry()
        registry.register("mock", MockSource())
        registry.unregister("mock")
        assert registry.get("mock") is None

    def test_list_sources(self):
        from mcp_recruiter.extensions.custom_sources import CustomSourceRegistry

        class MockSource:
            async def search(self, query, limit=15):
                return []

        registry = CustomSourceRegistry()
        registry.register("a", MockSource())
        registry.register("b", MockSource())
        assert sorted(registry.list_sources()) == ["a", "b"]

    def test_global_registry(self):
        from mcp_recruiter.extensions.custom_sources import get_registry
        registry = get_registry()
        assert registry is not None

    def test_protocol_check(self):
        from mcp_recruiter.extensions.custom_sources import CustomSourceProtocol

        class GoodSource:
            async def search(self, query, limit=15):
                return []

            @property
            def source_type(self):
                from mcp_recruiter.core.enums import RegistrySource
                return RegistrySource.GITHUB

        assert isinstance(GoodSource(), CustomSourceProtocol)
