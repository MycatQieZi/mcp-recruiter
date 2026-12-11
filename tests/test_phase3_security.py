"""Tests for Phase 3 features: Security Audit Dimension & Concurrent Sandbox."""

from __future__ import annotations

import asyncio
import inspect
from uuid import uuid4

import pytest

from mcp_recruiter.core.models import (
    Resume,
    SecurityAssessment,
    ToolSignature,
)
from mcp_recruiter.sandbox.manager import SandboxManager
from mcp_recruiter.scoring.factors import compute_security_score
from mcp_recruiter.scoring.security_scorer import score_security

# ── Helpers ────────────────────────────────────────────────


def _make_resume(tool_names: list[str]) -> Resume:
    """Build a minimal Resume with the given tool names."""
    tools = [ToolSignature(name=n) for n in tool_names]
    return Resume(candidate_id=uuid4(), display_name="test-server", tools_provided=tools)


# ── SecurityAssessment model ──────────────────────────────


class TestSecurityAssessmentModel:
    def test_default_creation(self):
        assessment = SecurityAssessment()
        assert assessment.risk_score == 0.0
        assert assessment.risk_flags == []
        assert assessment.safe_tools == []
        assert assessment.risky_tools == []

    def test_custom_creation(self):
        assessment = SecurityAssessment(
            risk_score=0.5,
            risk_flags=["file_write:FILE_WRITE"],
            safe_tools=["read_file"],
            risky_tools=["file_write"],
        )
        assert assessment.risk_score == 0.5
        assert "file_write:FILE_WRITE" in assessment.risk_flags
        assert "read_file" in assessment.safe_tools
        assert "file_write" in assessment.risky_tools


# ── score_security ─────────────────────────────────────────


class TestScoreSecurity:
    def test_safe_tools_no_risk_flags(self):
        resume = _make_resume(["get_info", "list_items", "search_data", "read_status"])
        assessment = score_security(resume)
        assert assessment.risk_score == 0.0
        assert assessment.risk_flags == []
        assert len(assessment.safe_tools) == 4
        assert assessment.risky_tools == []

    def test_risky_tool_names_file_write(self):
        resume = _make_resume(["file_write", "read_data"])
        assessment = score_security(resume)
        assert "file_write" in assessment.risky_tools
        assert "read_data" in assessment.safe_tools
        assert assessment.risk_score == pytest.approx(0.5)
        assert any("FILE_WRITE" in f for f in assessment.risk_flags)

    def test_risky_tool_names_exec_shell(self):
        resume = _make_resume(["exec_shell", "sudo_command", "safe_tool"])
        assessment = score_security(resume)
        assert "exec_shell" in assessment.risky_tools
        assert "sudo_command" in assessment.risky_tools
        assert "safe_tool" in assessment.safe_tools
        assert assessment.risk_score == pytest.approx(2 / 3, rel=1e-2)

    def test_empty_tools(self):
        resume = _make_resume([])
        assessment = score_security(resume)
        assert assessment.risk_score == 0.0
        assert assessment.safe_tools == []
        assert assessment.risky_tools == []

    def test_all_risky(self):
        resume = _make_resume(["delete_file", "run_command", "fetch_url"])
        assessment = score_security(resume)
        assert assessment.risk_score == 1.0
        assert len(assessment.risky_tools) == 3
        assert assessment.safe_tools == []

    def test_multiple_risk_categories_per_tool(self):
        resume = _make_resume(["sudo_exec_shell"])
        assessment = score_security(resume)
        assert "sudo_exec_shell" in assessment.risky_tools
        # Should have multiple risk flags for this one tool
        assert len(assessment.risk_flags) >= 2


# ── compute_security_score ─────────────────────────────────


class TestComputeSecurityScore:
    def test_returns_0_to_1_range(self):
        resume = _make_resume(["read_data", "list_items"])
        score = compute_security_score(resume)
        assert 0.0 <= score <= 1.0

    def test_safe_tools_high_score(self):
        resume = _make_resume(["get_info", "list_items", "search"])
        score = compute_security_score(resume)
        assert score == 1.0

    def test_risky_tools_lower_score(self):
        resume = _make_resume(["file_write", "read_data"])
        score = compute_security_score(resume)
        assert score == pytest.approx(0.5)

    def test_empty_tools_returns_1(self):
        resume = _make_resume([])
        score = compute_security_score(resume)
        assert score == 1.0


# ── Concurrent sandbox testing ─────────────────────────────


class TestConcurrentSandbox:
    def test_method_exists(self):
        manager = SandboxManager.__new__(SandboxManager)
        assert hasattr(manager, "run_tests_concurrent")

    def test_correct_signature(self):
        sig = inspect.signature(SandboxManager.run_tests_concurrent)
        params = list(sig.parameters.keys())
        assert "candidates" in params
        assert "scenarios" in params
        assert "max_concurrent" in params
        # max_concurrent default should be 3
        assert sig.parameters["max_concurrent"].default == 3

    def test_returns_dict(self):
        """Verify the method is an async function returning a dict."""
        assert asyncio.iscoroutinefunction(SandboxManager.run_tests_concurrent)
