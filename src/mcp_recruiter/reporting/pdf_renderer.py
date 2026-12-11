"""PDF report renderer — generates PDF or fallback formats."""

from __future__ import annotations

import logging
from pathlib import Path

from ..core.models import JobDescription, ScoreCard

logger = logging.getLogger(__name__)


def render_pdf(score_cards: list[ScoreCard], job: JobDescription, output_path: str) -> str:
    """Generate a PDF report from score cards.

    Attempts to use available PDF libraries in order of preference:
    1. reportlab (if installed)
    2. Fallback to HTML generation with .html extension
    3. Fallback to plain text with .txt extension

    Returns the path to the generated file.
    """
    output = Path(output_path)

    # Try reportlab first
    try:
        return _render_with_reportlab(score_cards, job, str(output))
    except ImportError:
        logger.debug("reportlab not available, trying HTML fallback")

    # Fallback to HTML
    try:
        html_path = str(output.with_suffix(".html"))
        return _render_html_fallback(score_cards, job, html_path)
    except Exception as e:
        logger.warning(f"HTML fallback failed: {e}")

    # Final fallback to plain text
    txt_path = str(output.with_suffix(".txt"))
    return _render_text_fallback(score_cards, job, txt_path)


def _render_with_reportlab(
    score_cards: list[ScoreCard], job: JobDescription, output_path: str,
) -> str:
    """Render PDF using reportlab library."""
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    doc = SimpleDocTemplate(output_path, pagesize=A4)
    styles = getSampleStyleSheet()
    elements = []

    # Title
    title = Paragraph(f"MCP Recruiter Report: {job.title}", styles["Title"])
    elements.append(title)
    elements.append(Spacer(1, 20))

    # Summary
    summary = Paragraph(f"Total Candidates: {len(score_cards)}", styles["Normal"])
    elements.append(summary)
    elements.append(Spacer(1, 20))

    # Score table
    table_data = [["Rank", "Candidate", "Composite", "Capability", "Health", "Ecosystem", "Test"]]
    for card in score_cards:
        table_data.append([
            str(card.rank),
            card.display_name,
            f"{card.composite_score:.1f}",
            f"{card.capability_score:.2f}",
            f"{card.health_score:.2f}",
            f"{card.ecosystem_score:.2f}",
            f"{card.test_score:.2f}",
        ])

    table = Table(table_data)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), "grey"),
        ("TEXTCOLOR", (0, 0), (-1, 0), "white"),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 10),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 12),
        ("BACKGROUND", (0, 1), (-1, -1), "beige"),
        ("GRID", (0, 0), (-1, -1), 1, "black"),
    ]))
    elements.append(table)

    doc.build(elements)
    return output_path


def _render_html_fallback(
    score_cards: list[ScoreCard], job: JobDescription, output_path: str,
) -> str:
    """Render HTML fallback when PDF libraries unavailable."""
    html = f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <title>MCP Recruiter Report: {job.title}</title>
    <style>
        body {{ font-family: Arial, sans-serif; margin: 40px; }}
        h1 {{ color: #333; }}
        table {{ border-collapse: collapse; width: 100%; margin-top: 20px; }}
        th, td {{ border: 1px solid #ddd; padding: 12px; text-align: left; }}
        th {{ background-color: #4CAF50; color: white; }}
        tr:nth-child(even) {{ background-color: #f2f2f2; }}
    </style>
</head>
<body>
    <h1>MCP Recruiter Report: {job.title}</h1>
    <p>Total Candidates: {len(score_cards)}</p>
    <table>
        <tr>
            <th>Rank</th>
            <th>Candidate</th>
            <th>Composite</th>
            <th>Capability</th>
            <th>Health</th>
            <th>Ecosystem</th>
            <th>Test</th>
        </tr>
"""
    for card in score_cards:
        html += f"""        <tr>
            <td>{card.rank}</td>
            <td>{card.display_name}</td>
            <td>{card.composite_score:.1f}</td>
            <td>{card.capability_score:.2f}</td>
            <td>{card.health_score:.2f}</td>
            <td>{card.ecosystem_score:.2f}</td>
            <td>{card.test_score:.2f}</td>
        </tr>
"""

    html += """    </table>
</body>
</html>
"""
    Path(output_path).write_text(html, encoding="utf-8")
    return output_path


def _render_text_fallback(
    score_cards: list[ScoreCard], job: JobDescription, output_path: str,
) -> str:
    """Render plain text fallback."""
    lines = [
        f"MCP Recruiter Report: {job.title}",
        "=" * 60,
        f"Total Candidates: {len(score_cards)}",
        "",
        "Rank | Candidate          | Composite | Cap  | Health | Eco  | Test",
        "-" * 80,
    ]

    for card in score_cards:
        lines.append(
            f"{card.rank:4d} | {card.display_name:20s} | {card.composite_score:9.1f} | "
            f"{card.capability_score:.2f} | {card.health_score:.2f} | "
            f"{card.ecosystem_score:.2f} | {card.test_score:.2f}"
        )

    text = "\n".join(lines)
    Path(output_path).write_text(text, encoding="utf-8")
    return output_path
