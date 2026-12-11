"""Unit tests for core models."""

from __future__ import annotations

import pytest

from mcp_recruiter.core.models import (
    HardRequirements,
    HealthMetrics,
    JobDescription,
    Resume,
    ScoreWeights,
)
from mcp_recruiter.core.enums import ScoringPreset


class TestScoreWeights:
    """Test ScoreWeights preset initialization."""

    def test_default_weights(self):
        """Default weights should be capability=0.30, health=0.15, etc."""
        w = ScoreWeights()
        assert w.capability == 0.30
        assert w.health == 0.15
        assert w.ecosystem == 0.15
        assert w.test == 0.40

    def test_balanced_preset(self):
        """BALANCED preset should set all weights to 0.25."""
        w = ScoreWeights(preset=ScoringPreset.BALANCED)
        assert w.capability == 0.25
        assert w.health == 0.25
        assert w.ecosystem == 0.25
        assert w.test == 0.25

    def test_perf_first_preset(self):
        """PERF_FIRST preset should weight test at 0.50."""
        w = ScoreWeights(preset=ScoringPreset.PERF_FIRST)
        assert w.test == 0.50
        assert w.capability == 0.20

    def test_community_first_preset(self):
        """COMMUNITY_FIRST preset should weight health+ecosystem at 0.60."""
        w = ScoreWeights(preset=ScoringPreset.COMMUNITY_FIRST)
        assert w.health == 0.30
        assert w.ecosystem == 0.30


class TestHardRequirements:
    """Test HardRequirements defaults."""

    def test_defaults_are_none(self):
        """All numeric requirements should default to None (no limit)."""
        h = HardRequirements()
        assert h.min_stars is None
        assert h.max_days_since_update is None
        assert h.min_tool_count is None
        assert h.require_license is False


class TestJobDescription:
    """Test JobDescription model."""

    def test_minimal_creation(self):
        """JobDescription should be creatable with just a title."""
        jd = JobDescription(title="Test Job")
        assert jd.title == "Test Job"
        assert jd.required_capabilities == []
        assert jd.top_n_candidates == 5

    def test_full_creation(self):
        """JobDescription should accept all fields."""
        jd = JobDescription(
            title="MCP Server",
            problem_statement="Need a filesystem server",
            required_capabilities=["file", "search"],
            hard_requirements=HardRequirements(min_stars=10),
            top_n_candidates=3,
        )
        assert len(jd.required_capabilities) == 2
        assert jd.hard_requirements.min_stars == 10


class TestResume:
    """Test Resume model."""

    def test_creation_with_health(self):
        """Resume should accept health metrics."""
        from uuid import uuid4
        r = Resume(
            candidate_id=uuid4(),
            display_name="test-server",
            health=HealthMetrics(stars=100, open_issues=5),
        )
        assert r.health.stars == 100
        assert r.health.open_issues == 5
