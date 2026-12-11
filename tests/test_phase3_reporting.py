"""Phase 3 tests — HTML interactivity and Markdown export."""

from __future__ import annotations

import tempfile
from pathlib import Path
from uuid import uuid4

from mcp_recruiter.core.models import (
    JobDescription,
    PipelineReport,
    ScoreCard,
)
from mcp_recruiter.reporting.html_render import render_html
from mcp_recruiter.reporting.markdown_renderer import render_markdown, save_markdown


def _make_score_cards() -> list[ScoreCard]:
    """Create synthetic score cards for testing."""
    return [
        ScoreCard(
            candidate_id=uuid4(),
            display_name="alpha-server",
            capability_score=0.85,
            health_score=0.72,
            ecosystem_score=0.60,
            test_score=0.90,
            composite_score=78.5,
            rank=1,
            strengths=["能力匹配度高", "测试表现优异"],
            weaknesses=["生态薄弱"],
            factor_breakdown={
                "capability_tool_count": 8.0,
                "capability_match": 0.85,
                "health_stars": 500.0,
            },
        ),
        ScoreCard(
            candidate_id=uuid4(),
            display_name="beta-tool",
            capability_score=0.50,
            health_score=0.40,
            ecosystem_score=0.30,
            test_score=0.55,
            composite_score=42.0,
            rank=2,
            strengths=["项目健康度好"],
            weaknesses=["能力匹配度不足", "生态薄弱"],
            factor_breakdown={
                "capability_tool_count": 3.0,
                "capability_match": 0.50,
                "health_stars": 100.0,
            },
        ),
        ScoreCard(
            candidate_id=uuid4(),
            display_name="gamma-mcp",
            capability_score=0.20,
            health_score=0.15,
            ecosystem_score=0.10,
            test_score=0.0,
            composite_score=15.0,
            rank=3,
            strengths=[],
            weaknesses=["能力匹配度不足", "项目活跃度低"],
            factor_breakdown={},
        ),
    ]


def _make_job() -> JobDescription:
    """Create a synthetic job description for testing."""
    return JobDescription(
        title="Test MCP Engineer",
        problem_statement="Need a great MCP server for file operations",
        required_capabilities=["file_read", "file_write"],
        preferred_capabilities=["search"],
    )


class TestMarkdownRender:
    """Test render_markdown produces valid markdown with expected sections."""

    def test_render_markdown_has_title(self):
        """Markdown output should contain the job title."""
        cards = _make_score_cards()
        job = _make_job()
        md = render_markdown(cards, job)
        assert "Test MCP Engineer" in md
        assert "# MCP Recruiter" in md

    def test_render_markdown_has_summary_table(self):
        """Markdown output should contain a summary table with headers."""
        cards = _make_score_cards()
        job = _make_job()
        md = render_markdown(cards, job)
        assert "候选人总览" in md
        assert "| 排名 |" in md
        assert "|------|" in md

    def test_render_markdown_has_candidate_details(self):
        """Markdown output should contain detailed sections for each candidate."""
        cards = _make_score_cards()
        job = _make_job()
        md = render_markdown(cards, job)
        assert "候选人详情" in md
        assert "### #1 alpha-server" in md
        assert "### #2 beta-tool" in md
        assert "### #3 gamma-mcp" in md

    def test_render_markdown_includes_scores(self):
        """Markdown output should include candidate names and their scores."""
        cards = _make_score_cards()
        job = _make_job()
        md = render_markdown(cards, job)
        assert "alpha-server" in md
        assert "78.5" in md
        assert "beta-tool" in md
        assert "42.0" in md

    def test_render_markdown_includes_strengths_weaknesses(self):
        """Markdown output should include strengths and weaknesses."""
        cards = _make_score_cards()
        job = _make_job()
        md = render_markdown(cards, job)
        assert "能力匹配度高" in md
        assert "测试表现优异" in md
        assert "生态薄弱" in md

    def test_render_markdown_has_rankings_section(self):
        """Markdown output should contain a rankings section."""
        cards = _make_score_cards()
        job = _make_job()
        md = render_markdown(cards, job)
        assert "## 排名" in md
        assert "推荐录用" in md
        assert "alpha-server" in md

    def test_render_markdown_includes_factor_breakdown(self):
        """Markdown output should include factor breakdown details."""
        cards = _make_score_cards()
        job = _make_job()
        md = render_markdown(cards, job)
        assert "评分明细" in md
        assert "capability_match" in md

    def test_render_markdown_empty_cards(self):
        """Markdown output should handle empty candidate list gracefully."""
        job = _make_job()
        md = render_markdown([], job)
        assert "Test MCP Engineer" in md
        assert "无候选人数据" in md


class TestSaveMarkdown:
    """Test save_markdown writes file to disk."""

    def test_save_markdown_creates_file(self):
        """save_markdown should create a file at the specified path."""
        cards = _make_score_cards()
        job = _make_job()
        with tempfile.TemporaryDirectory() as tmpdir:
            output_path = str(Path(tmpdir) / "report.md")
            result = save_markdown(cards, job, output_path)
            path = Path(output_path)
            assert path.exists()
            content = path.read_text(encoding="utf-8")
            assert content == result
            assert "alpha-server" in content

    def test_save_markdown_creates_parent_dirs(self):
        """save_markdown should create parent directories if needed."""
        cards = _make_score_cards()
        job = _make_job()
        with tempfile.TemporaryDirectory() as tmpdir:
            output_path = str(Path(tmpdir) / "subdir" / "nested" / "report.md")
            save_markdown(cards, job, output_path)
            assert Path(output_path).exists()

    def test_save_markdown_returns_string(self):
        """save_markdown should return the rendered markdown string."""
        cards = _make_score_cards()
        job = _make_job()
        with tempfile.TemporaryDirectory() as tmpdir:
            output_path = str(Path(tmpdir) / "report.md")
            result = save_markdown(cards, job, output_path)
            assert isinstance(result, str)
            assert len(result) > 0


class TestHTMLInteractivity:
    """Test HTML template contains interactive JS elements."""

    def test_html_has_sort_functionality(self):
        """HTML output should contain sortable column headers."""
        cards = _make_score_cards()
        job = _make_job()
        report = PipelineReport(
            job_id=job.id,
            job_title=job.title,
            score_cards=cards,
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            output_path = str(Path(tmpdir) / "report.html")
            html = render_html(report, output_path)
            assert 'data-sort="name"' in html
            assert 'data-sort="composite"' in html
            assert 'data-sort="capability"' in html
            assert 'data-sort="health"' in html
            assert 'data-sort="ecosystem"' in html
            assert 'data-sort="test"' in html
            assert "sortable" in html

    def test_html_has_filter_functionality(self):
        """HTML output should contain a filter/search input."""
        cards = _make_score_cards()
        job = _make_job()
        report = PipelineReport(
            job_id=job.id,
            job_title=job.title,
            score_cards=cards,
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            output_path = str(Path(tmpdir) / "report.html")
            html = render_html(report, output_path)
            assert "candidate-filter" in html
            assert "filter" in html.lower()

    def test_html_has_expandable_details(self):
        """HTML output should contain expandable detail rows."""
        cards = _make_score_cards()
        job = _make_job()
        report = PipelineReport(
            job_id=job.id,
            job_title=job.title,
            score_cards=cards,
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            output_path = str(Path(tmpdir) / "report.html")
            html = render_html(report, output_path)
            assert "detail-row" in html
            assert "candidate-row" in html
            assert "detail-content" in html

    def test_html_preserves_chart_js(self):
        """HTML output should still contain Chart.js chart elements."""
        cards = _make_score_cards()
        job = _make_job()
        report = PipelineReport(
            job_id=job.id,
            job_title=job.title,
            score_cards=cards,
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            output_path = str(Path(tmpdir) / "report.html")
            html = render_html(report, output_path)
            assert "barChart" in html
            assert "radarChart" in html
            assert "new Chart" in html

    def test_html_contains_candidate_data(self):
        """HTML output should contain candidate names and score data attributes."""
        cards = _make_score_cards()
        job = _make_job()
        report = PipelineReport(
            job_id=job.id,
            job_title=job.title,
            score_cards=cards,
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            output_path = str(Path(tmpdir) / "report.html")
            html = render_html(report, output_path)
            assert "alpha-server" in html
            assert "beta-tool" in html
            assert "data-composite" in html
