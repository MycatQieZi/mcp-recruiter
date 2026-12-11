"""Scoring factors — individual scoring dimension definitions.

This module is the canonical source for all scoring logic.
Both ScoringEngine (final interview) and pipeline screening use these functions.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from ..core.models import JobDescription, Resume, TestResult


@dataclass
class ScoringFactor:
    """A single scoring factor with its weight in its parent dimension."""

    name: str
    weight: float
    compute: Callable[[Resume, JobDescription, list[TestResult]], float]


# ── Raw factor functions ────────────────────────────────


def factor_tool_count(resume: Resume, _job: JobDescription, _tests: list[TestResult]) -> float:
    return float(len(resume.tools_provided))


def factor_capability_match(resume: Resume, job: JobDescription, _tests: list[TestResult]) -> float:
    if not job.required_capabilities:
        return 1.0
    resume_caps = set(t.name.lower() for t in resume.tools_provided)
    required = set(c.lower() for c in job.required_capabilities)
    intersection = resume_caps & required
    union = resume_caps | required
    return len(intersection) / len(union) if union else 0.0


def factor_stars(resume: Resume, _job: JobDescription, _tests: list[TestResult]) -> float:
    return float(resume.health.stars)


def factor_issue_health(resume: Resume, _job: JobDescription, _tests: list[TestResult]) -> float:
    return 1.0 - (resume.health.open_issues / (resume.health.open_issues + 10))


def factor_recency(resume: Resume, _job: JobDescription, _tests: list[TestResult]) -> float:
    if resume.health.last_commit_date:
        days = max(0, (datetime.now() - resume.health.last_commit_date.replace(tzinfo=None)).days)
        return 1.0 / (1.0 + days / 365.0)
    return 0.0


def factor_contributors(resume: Resume, _job: JobDescription, _tests: list[TestResult]) -> float:
    return float(resume.health.contributor_count)


def factor_ecosystem_adoption(
    resume: Resume, _job: JobDescription, _tests: list[TestResult],
) -> float:
    return float(resume.ecosystem.dependents)


def factor_documentation(resume: Resume, _job: JobDescription, _tests: list[TestResult]) -> float:
    return resume.ecosystem.documentation_score


def factor_downloads(resume: Resume, _job: JobDescription, _tests: list[TestResult]) -> float:
    return float(resume.ecosystem.downloads_weekly or 0)


def factor_test_success(resume: Resume, _job: JobDescription, tests: list[TestResult]) -> float:
    if not tests:
        return 0.0
    return sum(t.success_rate for t in tests) / len(tests)


def factor_test_latency(resume: Resume, _job: JobDescription, tests: list[TestResult]) -> float:
    if not tests:
        return 0.0
    avg_p95 = sum(t.p95_latency_ms for t in tests) / len(tests)
    return 1.0 / (1.0 + avg_p95 / 5000.0)


def factor_output_quality(resume: Resume, _job: JobDescription, tests: list[TestResult]) -> float:
    if not tests:
        return 0.0
    return sum(t.output_quality_score for t in tests) / len(tests)


# ── Normalization helpers ───────────────────────────────


def _log_normalize(value: float, max_val: float) -> float:
    """Log-scale normalization to 0-1 range."""
    if value <= 0:
        return 0.0
    return math.log(value + 1) / math.log(max_val + 1)


# ── Dimension-level score functions (normalized 0-1) ───


def compute_capability_score(resume: Resume, job: JobDescription) -> float:
    """Compute capability dimension score (0-1).

    Delegates to soft_scorer for complex capability matching logic,
    which handles MCP vs generic candidate types differently.
    """
    from ..screening.soft_scorer import score_capability
    return score_capability(resume, job)


def compute_health_score(resume: Resume) -> float:
    """Compute health dimension score (0-1) from individual factors."""
    factors: list[tuple[float, float]] = [
        (_log_normalize(factor_stars(resume, _noop_job(), []), 10000), 0.2),
        (factor_issue_health(resume, _noop_job(), []), 0.2),
        (factor_recency(resume, _noop_job(), []), 0.4),
        (_log_normalize(factor_contributors(resume, _noop_job(), []), 50), 0.1),
    ]
    # Release cadence
    health = resume.health
    if health.release_frequency_days and health.release_frequency_days > 0:
        cadence = 1.0 / (1.0 + health.release_frequency_days / 90.0)
    else:
        cadence = 0.3
    factors.append((cadence, 0.1))
    return sum(s * w for s, w in factors)


def compute_ecosystem_score(resume: Resume) -> float:
    """Compute ecosystem dimension score (0-1) from individual factors."""
    factors: list[tuple[float, float]] = [
        (_log_normalize(factor_ecosystem_adoption(resume, _noop_job(), []), 500), 0.5),
        (factor_documentation(resume, _noop_job(), []), 0.3),
        (_log_normalize(factor_downloads(resume, _noop_job(), []), 50000), 0.2),
    ]
    return sum(s * w for s, w in factors)


def compute_security_score(resume: Resume) -> float:
    """Compute security score (0-1) from security assessment.

    Safer servers get higher scores: returns 1.0 - risk_score.
    """
    from .security_scorer import score_security

    assessment = score_security(resume)
    return 1.0 - assessment.risk_score


def compute_test_score(tests: list[TestResult]) -> float:
    """Compute test dimension score (0-1) from individual factors."""
    if not tests:
        return 0.0
    success = factor_test_success(_noop_resume(), _noop_job(), tests)
    latency = factor_test_latency(_noop_resume(), _noop_job(), tests)
    quality = factor_output_quality(_noop_resume(), _noop_job(), tests)
    return 0.5 * success + 0.25 * quality + 0.25 * latency


def compute_compatibility_score(resume: Resume) -> float:
    """Compute compatibility score (0-1) between resume and current system.

    Delegates to compatibility module for version/OS checking.
    """
    from .compatibility import score_compatibility

    result = score_compatibility(resume)
    return result.score


# ── Noop helpers for factor functions that need job/resume ─


def _noop_job() -> JobDescription:
    """Minimal JobDescription for factor functions that don't use it."""
    return JobDescription(title="")


def _noop_resume() -> Resume:
    """Minimal Resume for factor functions that don't use it."""
    from uuid import uuid4
    return Resume(candidate_id=uuid4(), display_name="")


# ── Plugin factor integration ────────────────────────────


def compute_plugin_score(resume: Resume, job: JobDescription) -> float:
    """Compute aggregated score from all registered plugin factors.

    Delegates to the global FactorPluginRegistry. Returns 0.0 when no
    plugins are registered.
    """
    from .plugin_factors import get_plugin_registry
    return get_plugin_registry().compute_plugin_score(resume, job)
