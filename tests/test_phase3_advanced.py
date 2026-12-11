"""Phase 3 advanced features tests."""

from __future__ import annotations

import tempfile
from pathlib import Path
from uuid import uuid4

from mcp_recruiter.core.models import (
    ComparisonResult,
    JobDescription,
    Resume,
    ScoreCard,
)
from mcp_recruiter.scoring.compare import compare_jobs
from mcp_recruiter.scoring.compatibility import (
    CompatibilityScore,
    score_compatibility,
)
from mcp_recruiter.scoring.engine import ScoringEngine

# ── 3.10 Compare Mode Tests ──────────────────────────────


def test_comparison_result_model_creation():
    """Test ComparisonResult model can be created."""
    result = ComparisonResult()
    assert result.matrix == {}
    assert result.best_per_job == {}
    assert result.best_job_per_candidate == {}


def test_comparison_result_with_data():
    """Test ComparisonResult model with data."""
    result = ComparisonResult(
        matrix={
            "Job A": {"Candidate 1": 85.0, "Candidate 2": 72.0},
            "Job B": {"Candidate 1": 68.0, "Candidate 2": 91.0},
        },
        best_per_job={"Job A": "Candidate 1", "Job B": "Candidate 2"},
        best_job_per_candidate={"Candidate 1": "Job A", "Candidate 2": "Job B"},
    )
    assert result.matrix["Job A"]["Candidate 1"] == 85.0
    assert result.best_per_job["Job A"] == "Candidate 1"
    assert result.best_job_per_candidate["Candidate 2"] == "Job B"


def test_compare_jobs_produces_correct_matrix_structure():
    """Test compare_jobs produces correct matrix structure."""
    # Create test data
    job1 = JobDescription(title="Backend Developer")
    job2 = JobDescription(title="Frontend Developer")

    resume1 = Resume(
        candidate_id=uuid4(),
        display_name="Server Tool",
        tools_provided=[],
    )
    resume2 = Resume(
        candidate_id=uuid4(),
        display_name="Client Tool",
        tools_provided=[],
    )

    engine = ScoringEngine()

    # Run comparison
    result = compare_jobs([job1, job2], [resume1, resume2], engine)

    # Verify matrix structure
    assert isinstance(result.matrix, dict)
    assert "Backend Developer" in result.matrix
    assert "Frontend Developer" in result.matrix
    assert "Server Tool" in result.matrix["Backend Developer"]
    assert "Client Tool" in result.matrix["Backend Developer"]

    # Verify best_per_job
    assert isinstance(result.best_per_job, dict)
    assert "Backend Developer" in result.best_per_job
    assert "Frontend Developer" in result.best_per_job

    # Verify best_job_per_candidate
    assert isinstance(result.best_job_per_candidate, dict)
    assert "Server Tool" in result.best_job_per_candidate
    assert "Client Tool" in result.best_job_per_candidate


def test_compare_jobs_scores_are_floats():
    """Test that compare_jobs returns float scores."""
    job = JobDescription(title="Test Job")
    resume = Resume(candidate_id=uuid4(), display_name="Test Tool")
    engine = ScoringEngine()

    result = compare_jobs([job], [resume], engine)

    score = result.matrix["Test Job"]["Test Tool"]
    assert isinstance(score, float)
    assert 0.0 <= score <= 100.0


# ── 3.11 Compatibility Scoring Tests ─────────────────────


def test_compatibility_score_model_creation():
    """Test CompatibilityScore model can be created."""
    score = CompatibilityScore()
    assert score.python_version_match == 0.0
    assert score.node_version_match == 0.0
    assert score.os_compatible == []
    assert score.score == 0.0


def test_compatibility_score_with_data():
    """Test CompatibilityScore model with data."""
    score = CompatibilityScore(
        python_version_match=0.9,
        node_version_match=0.8,
        os_compatible=["Linux", "macOS"],
        score=0.85,
    )
    assert score.python_version_match == 0.9
    assert score.node_version_match == 0.8
    assert "Linux" in score.os_compatible
    assert score.score == 0.85


def test_score_compatibility_returns_valid_scores():
    """Test score_compatibility returns valid scores."""
    resume = Resume(
        candidate_id=uuid4(),
        display_name="Test Tool",
        raw_metadata={
            "engines": {"python": ">=3.11"},
            "requires_python": ">=3.11",
        },
    )

    result = score_compatibility(resume)

    assert isinstance(result, CompatibilityScore)
    assert 0.0 <= result.python_version_match <= 1.0
    assert 0.0 <= result.node_version_match <= 1.0
    assert 0.0 <= result.score <= 1.0
    assert isinstance(result.os_compatible, list)


def test_score_compatibility_with_classifiers():
    """Test score_compatibility with classifier metadata."""
    resume = Resume(
        candidate_id=uuid4(),
        display_name="Test Tool",
        raw_metadata={
            "classifiers": [
                "Programming Language :: Python :: 3.11",
                "Operating System :: POSIX :: Linux",
            ],
        },
    )

    result = score_compatibility(resume)

    assert isinstance(result, CompatibilityScore)
    assert len(result.os_compatible) > 0


def test_score_compatibility_empty_metadata():
    """Test score_compatibility with empty metadata."""
    resume = Resume(
        candidate_id=uuid4(),
        display_name="Test Tool",
        raw_metadata={},
    )

    result = score_compatibility(resume)

    assert isinstance(result, CompatibilityScore)
    # Should return default values when no metadata
    assert 0.0 <= result.score <= 1.0


# ── 3.12 Run Summary Persistence Tests ───────────────────


def test_pipeline_run_summary_model_creation():
    """Test PipelineRunSummary model can be created."""
    from mcp_recruiter.core.run_summary import PipelineRunSummary

    summary = PipelineRunSummary(
        job_title="Test Job",
        search_queries=["test query"],
        candidate_count=5,
        top_candidates=["Tool A", "Tool B"],
        report_path="/tmp/report.html",
        duration_seconds=120.5,
    )

    assert summary.job_title == "Test Job"
    assert summary.search_queries == ["test query"]
    assert summary.candidate_count == 5
    assert summary.top_candidates == ["Tool A", "Tool B"]
    assert summary.report_path == "/tmp/report.html"
    assert summary.duration_seconds == 120.5
    assert isinstance(summary.run_id, type(uuid4()))


def test_run_summary_store_save_load_roundtrip():
    """Test RunSummaryStore save/load roundtrip."""
    from mcp_recruiter.core.run_summary import (
        PipelineRunSummary,
        RunSummaryStore,
    )

    with tempfile.TemporaryDirectory() as tmpdir:
        store = RunSummaryStore(storage_dir=tmpdir)

        # Create summary
        summary = PipelineRunSummary(
            job_title="Backend Developer",
            search_queries=["python", "api"],
            candidate_count=10,
            top_candidates=["FastAPI Tool", "Django Tool"],
            report_path="/tmp/report.html",
            duration_seconds=95.3,
        )

        # Save
        filepath = store.save(summary)
        assert filepath.exists()

        # Load
        loaded = store.load(summary.run_id)
        assert loaded is not None
        assert loaded.run_id == summary.run_id
        assert loaded.job_title == summary.job_title
        assert loaded.search_queries == summary.search_queries
        assert loaded.candidate_count == summary.candidate_count
        assert loaded.top_candidates == summary.top_candidates
        assert loaded.report_path == summary.report_path
        assert loaded.duration_seconds == summary.duration_seconds


def test_run_summary_store_list_recent():
    """Test RunSummaryStore list_recent."""
    from mcp_recruiter.core.run_summary import (
        PipelineRunSummary,
        RunSummaryStore,
    )

    with tempfile.TemporaryDirectory() as tmpdir:
        store = RunSummaryStore(storage_dir=tmpdir)

        # Create multiple summaries
        for i in range(5):
            summary = PipelineRunSummary(
                job_title=f"Job {i}",
                candidate_count=i * 2,
            )
            store.save(summary)

        # List recent
        recent = store.list_recent(limit=3)
        assert len(recent) == 3
        assert all(isinstance(s, PipelineRunSummary) for s in recent)

        # List all
        all_summaries = store.list_recent(limit=10)
        assert len(all_summaries) == 5


def test_run_summary_store_load_nonexistent():
    """Test RunSummaryStore load with nonexistent ID."""
    from mcp_recruiter.core.run_summary import RunSummaryStore

    with tempfile.TemporaryDirectory() as tmpdir:
        store = RunSummaryStore(storage_dir=tmpdir)

        loaded = store.load(uuid4())
        assert loaded is None


# ── 3.8 PDF Export Tests ─────────────────────────────────


def test_pdf_renderer_module_exists():
    """Test PDF renderer module exists and has render_pdf function."""
    from mcp_recruiter.reporting import pdf_renderer

    assert hasattr(pdf_renderer, "render_pdf")
    assert callable(pdf_renderer.render_pdf)


def test_pdf_renderer_fallback_to_html():
    """Test PDF renderer falls back to HTML when PDF libs unavailable."""
    from mcp_recruiter.reporting.pdf_renderer import render_pdf

    # Create test data
    score_cards = [
        ScoreCard(
            candidate_id=uuid4(),
            display_name="Test Tool",
            composite_score=85.5,
            capability_score=0.8,
            health_score=0.7,
            ecosystem_score=0.6,
            test_score=0.9,
            rank=1,
        ),
    ]
    job = JobDescription(title="Test Job")

    with tempfile.TemporaryDirectory() as tmpdir:
        output_path = str(Path(tmpdir) / "report.pdf")
        result_path = render_pdf(score_cards, job, output_path)

        # Should produce some output file (PDF, HTML, or TXT)
        assert Path(result_path).exists()


def test_pdf_renderer_text_fallback():
    """Test PDF renderer text fallback works."""
    from mcp_recruiter.reporting.pdf_renderer import _render_text_fallback

    score_cards = [
        ScoreCard(
            candidate_id=uuid4(),
            display_name="Test Tool",
            composite_score=75.0,
            capability_score=0.7,
            health_score=0.6,
            ecosystem_score=0.5,
            test_score=0.8,
            rank=1,
        ),
    ]
    job = JobDescription(title="Test Job")

    with tempfile.TemporaryDirectory() as tmpdir:
        output_path = str(Path(tmpdir) / "report.txt")
        result_path = _render_text_fallback(score_cards, job, output_path)

        assert Path(result_path).exists()
        content = Path(result_path).read_text()
        assert "Test Job" in content
        assert "Test Tool" in content


# ── Integration Tests ─────────────────────────────────────


def test_compatibility_score_integration():
    """Test compute_compatibility_score from factors module."""
    from mcp_recruiter.scoring.factors import compute_compatibility_score

    resume = Resume(
        candidate_id=uuid4(),
        display_name="Test Tool",
        raw_metadata={"requires_python": ">=3.11"},
    )

    score = compute_compatibility_score(resume)
    assert isinstance(score, float)
    assert 0.0 <= score <= 1.0


def test_comparison_result_in_models():
    """Test ComparisonResult is available in models module."""
    from mcp_recruiter.core import models

    assert hasattr(models, "ComparisonResult")
    result = models.ComparisonResult()
    assert isinstance(result, models.ComparisonResult)
