"""Unit tests for hard filter logic."""

from __future__ import annotations

from datetime import datetime, timedelta
from uuid import uuid4

import pytest

from mcp_recruiter.core.models import HardRequirements, HealthMetrics, Resume, ToolSignature
from mcp_recruiter.screening.hard_filter import apply_hard_filters


def _make_resume(**health_kwargs) -> Resume:
    """Helper to create a Resume with custom health metrics."""
    return Resume(
        candidate_id=uuid4(),
        display_name="test-server",
        health=HealthMetrics(**health_kwargs),
        tools_provided=[ToolSignature(name="read_file"), ToolSignature(name="write_file")],
        license="MIT",
    )


class TestHardFilter:
    """Test apply_hard_filters function."""

    def test_passes_with_no_requirements(self):
        """Resume should pass when no hard requirements are set."""
        resume = _make_resume()
        result = apply_hard_filters(resume, HardRequirements())
        assert result.passed is True

    def test_fails_min_stars(self):
        """Resume should fail when stars < min_stars."""
        resume = _make_resume(stars=5)
        req = HardRequirements(min_stars=10)
        result = apply_hard_filters(resume, req)
        assert result.passed is False
        assert "Stars" in result.reason

    def test_passes_min_stars(self):
        """Resume should pass when stars >= min_stars."""
        resume = _make_resume(stars=100)
        req = HardRequirements(min_stars=10)
        result = apply_hard_filters(resume, req)
        assert result.passed is True

    def test_fails_max_days_since_update(self):
        """Resume should fail when last commit is too old."""
        old_date = datetime.now() - timedelta(days=400)
        resume = _make_resume(last_commit_date=old_date)
        req = HardRequirements(max_days_since_update=365)
        result = apply_hard_filters(resume, req)
        assert result.passed is False

    def test_fails_min_tool_count(self):
        """Resume should fail when tool count < min_tool_count."""
        resume = _make_resume()
        resume.tools_provided = [ToolSignature(name="read_file")]  # Only 1 tool
        req = HardRequirements(min_tool_count=3)
        result = apply_hard_filters(resume, req)
        assert result.passed is False

    def test_fails_require_license(self):
        """Resume should fail when require_license=True but no license."""
        resume = _make_resume()
        resume.license = ""
        req = HardRequirements(require_license=True)
        result = apply_hard_filters(resume, req)
        assert result.passed is False
        assert "license" in result.reason.lower()
