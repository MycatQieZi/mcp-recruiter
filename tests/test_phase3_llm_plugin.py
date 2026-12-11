"""Tests for Phase 3 features: LLM-assisted evaluation and scoring factor plugins."""

from __future__ import annotations

from dataclasses import dataclass
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from mcp_recruiter.core.llm_client import LLMClient
from mcp_recruiter.core.models import (
    JobDescription,
    LLMAssessment,
    Resume,
    ScoreCard,
    ToolSignature,
)
from mcp_recruiter.scoring.llm_evaluator import LLMEvaluator
from mcp_recruiter.scoring.plugin_factors import CustomFactor, FactorPluginRegistry

# ── Helpers ──────────────────────────────────────────────


def _make_resume() -> Resume:
    return Resume(
        candidate_id=uuid4(),
        display_name="test-mcp-server",
        description="A test MCP server providing file operations",
        one_line_pitch="File operations via MCP",
        tools_provided=[
            ToolSignature(name="read_file", description="Read a file"),
            ToolSignature(name="write_file", description="Write a file"),
        ],
    )


def _make_score_card(**overrides) -> ScoreCard:
    defaults = {
        "candidate_id": uuid4(),
        "display_name": "test-mcp-server",
        "capability_score": 0.8,
        "health_score": 0.6,
        "ecosystem_score": 0.4,
        "test_score": 0.7,
        "composite_score": 65.0,
    }
    defaults.update(overrides)
    return ScoreCard(**defaults)


def _make_job() -> JobDescription:
    return JobDescription(
        title="File Operations Server",
        required_capabilities=["read_file", "write_file"],
    )


# ── LLMAssessment model ─────────────────────────────────


class TestLLMAssessment:
    """Test LLMAssessment dataclass/model."""

    def test_default_creation(self):
        assessment = LLMAssessment()
        assert assessment.summary == ""
        assert assessment.strengths == []
        assert assessment.weaknesses == []
        assert assessment.use_cases == []
        assert assessment.concerns == []

    def test_full_creation(self):
        assessment = LLMAssessment(
            summary="A strong candidate",
            strengths=["Good tooling", "Active maintenance"],
            weaknesses=["Limited docs"],
            use_cases=["File operations"],
            concerns=["Small community"],
        )
        assert assessment.summary == "A strong candidate"
        assert len(assessment.strengths) == 2
        assert len(assessment.weaknesses) == 1
        assert len(assessment.use_cases) == 1
        assert len(assessment.concerns) == 1


# ── LLMEvaluator ────────────────────────────────────────


class TestLLMEvaluator:
    """Test LLMEvaluator with mock LLM and fallback."""

    @pytest.mark.asyncio
    async def test_fallback_when_llm_unavailable(self):
        """When LLM client has no API key, should return default assessment."""
        client = LLMClient(api_key="")
        evaluator = LLMEvaluator(llm_client=client)
        resume = _make_resume()
        score_card = _make_score_card(composite_score=75.0)

        result = await evaluator.evaluate(resume, score_card)

        assert isinstance(result, LLMAssessment)
        assert "75.0" in result.summary
        assert "High capability match" in result.strengths

    @pytest.mark.asyncio
    async def test_fallback_weak_candidate(self):
        """Low-score candidate should produce weakness-focused fallback."""
        client = LLMClient(api_key="")
        evaluator = LLMEvaluator(llm_client=client)
        resume = _make_resume()
        score_card = _make_score_card(
            capability_score=0.1,
            health_score=0.1,
            ecosystem_score=0.1,
            test_score=0.1,
            composite_score=15.0,
        )

        result = await evaluator.evaluate(resume, score_card)

        assert "Weak" in result.summary
        assert len(result.weaknesses) > 0

    @pytest.mark.asyncio
    async def test_llm_evaluation_with_mock(self):
        """When LLM is available, should call API and return parsed assessment."""
        mock_response = {
            "choices": [
                {
                    "message": {
                        "content": '{"summary": "Great candidate", '
                        '"strengths": ["Tooling"], '
                        '"weaknesses": ["Docs"], '
                        '"use_cases": ["File ops"], '
                        '"concerns": []}'
                    }
                }
            ]
        }

        client = MagicMock(spec=LLMClient)
        client.available = True
        client._chat_completion = AsyncMock(return_value=mock_response)
        client._parse_json_response = MagicMock(
            return_value={
                "summary": "Great candidate",
                "strengths": ["Tooling"],
                "weaknesses": ["Docs"],
                "use_cases": ["File ops"],
                "concerns": [],
            }
        )

        evaluator = LLMEvaluator(llm_client=client)
        resume = _make_resume()
        score_card = _make_score_card()

        result = await evaluator.evaluate(resume, score_card)

        assert result.summary == "Great candidate"
        assert "Tooling" in result.strengths
        client._chat_completion.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_llm_error_falls_back_to_default(self):
        """If LLM call raises, should fall back to default assessment."""
        client = MagicMock(spec=LLMClient)
        client.available = True
        client._chat_completion = AsyncMock(side_effect=RuntimeError("API error"))

        evaluator = LLMEvaluator(llm_client=client)
        resume = _make_resume()
        score_card = _make_score_card(composite_score=50.0)

        result = await evaluator.evaluate(resume, score_card)

        assert isinstance(result, LLMAssessment)
        assert "50.0" in result.summary


# ── CustomFactor protocol ───────────────────────────────


class TestCustomFactor:
    """Test CustomFactor protocol implementation."""

    def test_protocol_implementation(self):
        """A class with the right attributes should satisfy CustomFactor."""

        @dataclass
        class LicenseFactor:
            name: str = "license_check"
            weight: float = 1.0

            def compute(self, resume: Resume, job: JobDescription) -> float:
                return 1.0 if resume.license else 0.0

        factor = LicenseFactor()
        assert isinstance(factor, CustomFactor)
        assert factor.name == "license_check"
        assert factor.weight == 1.0

        resume = _make_resume()
        job = _make_job()
        score = factor.compute(resume, job)
        assert score == 0.0  # no license set

    def test_protocol_rejects_missing_compute(self):
        """An object without compute() should not satisfy the protocol."""

        @dataclass
        class BadFactor:
            name: str = "bad"
            weight: float = 1.0
            # Missing compute method

        factor = BadFactor()
        assert not isinstance(factor, CustomFactor)


# ── FactorPluginRegistry ────────────────────────────────


class TestFactorPluginRegistry:
    """Test FactorPluginRegistry register/get_all/compute."""

    def test_register_and_get_all(self):
        registry = FactorPluginRegistry()

        @dataclass
        class SimpleFactor:
            name: str = "simple"
            weight: float = 1.0

            def compute(self, resume: Resume, job: JobDescription) -> float:
                return 0.5

        factor = SimpleFactor()
        registry.register("simple", factor)

        all_factors = registry.get_all()
        assert len(all_factors) == 1
        assert all_factors[0].name == "simple"

    def test_empty_registry_compute_returns_zero(self):
        """compute_plugin_score with no plugins should return 0.0."""
        registry = FactorPluginRegistry()
        resume = _make_resume()
        job = _make_job()

        score = registry.compute_plugin_score(resume, job)
        assert score == 0.0

    def test_compute_plugin_score_aggregation(self):
        """compute_plugin_score should return weighted average of all plugins."""
        registry = FactorPluginRegistry()

        @dataclass
        class HighFactor:
            name: str = "high"
            weight: float = 1.0

            def compute(self, resume: Resume, job: JobDescription) -> float:
                return 1.0

        @dataclass
        class LowFactor:
            name: str = "low"
            weight: float = 1.0

            def compute(self, resume: Resume, job: JobDescription) -> float:
                return 0.0

        registry.register("high", HighFactor())
        registry.register("low", LowFactor())

        resume = _make_resume()
        job = _make_job()
        score = registry.compute_plugin_score(resume, job)
        # Average of 1.0 and 0.0 with equal weights = 0.5
        assert score == pytest.approx(0.5)

    def test_compute_plugin_score_in_01_range(self):
        """Result should always be clamped to 0-1."""
        registry = FactorPluginRegistry()

        @dataclass
        class OverFactor:
            name: str = "over"
            weight: float = 1.0

            def compute(self, resume: Resume, job: JobDescription) -> float:
                return 2.0  # Intentionally over 1.0

        registry.register("over", OverFactor())
        resume = _make_resume()
        job = _make_job()

        score = registry.compute_plugin_score(resume, job)
        assert 0.0 <= score <= 1.0

    def test_discover_entry_point_plugins_no_crash(self):
        """discover_entry_point_plugins should not crash even with no plugins."""
        registry = FactorPluginRegistry()
        registry.discover_entry_point_plugins()
        # Should not raise; may or may not find plugins


# ── compute_plugin_score wrapper in factors.py ──────────


class TestFactorsPluginIntegration:
    """Test the compute_plugin_score wrapper in factors module."""

    def test_wrapper_returns_zero_with_no_plugins(self):
        """The factors.compute_plugin_score wrapper should return 0.0 with no plugins."""
        from mcp_recruiter.scoring.factors import compute_plugin_score

        resume = _make_resume()
        job = _make_job()
        score = compute_plugin_score(resume, job)
        assert score == 0.0
