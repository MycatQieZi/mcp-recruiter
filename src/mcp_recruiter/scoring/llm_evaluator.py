"""LLM-assisted candidate evaluation — qualitative assessment via LLM."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from ..core.llm_client import LLMClient
from ..core.models import LLMAssessment, Resume, ScoreCard

logger = logging.getLogger(__name__)


@dataclass
class LLMEvaluator:
    """Evaluate candidates using LLM for qualitative insights."""

    llm_client: LLMClient

    async def evaluate(self, resume: Resume, score_card: ScoreCard) -> LLMAssessment:
        """Generate an LLM-based qualitative assessment for a candidate.

        If the LLM is unavailable, falls back to a threshold-based default assessment.
        """
        if not self.llm_client.available:
            return self._default_assessment(score_card)

        try:
            return await self._llm_evaluate(resume, score_card)
        except Exception:
            logger.warning("LLM evaluation failed, falling back to default assessment")
            return self._default_assessment(score_card)

    async def _llm_evaluate(self, resume: Resume, score_card: ScoreCard) -> LLMAssessment:
        """Perform LLM evaluation with API call."""
        tools_text = ", ".join(t.name for t in resume.tools_provided) or "None"
        scores_text = (
            f"capability={score_card.capability_score:.2f}, "
            f"health={score_card.health_score:.2f}, "
            f"ecosystem={score_card.ecosystem_score:.2f}, "
            f"test={score_card.test_score:.2f}, "
            f"composite={score_card.composite_score:.1f}/100"
        )

        prompt = f"""You are a technical recruiter evaluating a candidate for a job position.
Provide a qualitative assessment of this candidate.

CANDIDATE: {resume.display_name}
DESCRIPTION: {resume.description or resume.one_line_pitch or "No description available"}
TOOLS PROVIDED: {tools_text}
SCORES BREAKDOWN: {scores_text}

Return a JSON object with these fields:
- summary: A 1-2 sentence overall assessment
- strengths: Array of 2-4 strength descriptions
- weaknesses: Array of 1-3 weakness descriptions
- use_cases: Array of 1-3 recommended use cases for this candidate
- concerns: Array of 0-2 concerns about adopting this candidate
"""

        response = await self.llm_client._chat_completion(
            messages=[{"role": "user", "content": prompt}],
            response_format={"type": "json_object"},
            max_tokens=1000,
            temperature=0.3,
        )
        data = self.llm_client._parse_json_response(response)

        return LLMAssessment(
            summary=data.get("summary", ""),
            strengths=data.get("strengths", []),
            weaknesses=data.get("weaknesses", []),
            use_cases=data.get("use_cases", []),
            concerns=data.get("concerns", []),
        )

    @staticmethod
    def _default_assessment(score_card: ScoreCard) -> LLMAssessment:
        """Generate a default assessment based on score thresholds."""
        strengths: list[str] = []
        weaknesses: list[str] = []
        concerns: list[str] = []

        if score_card.capability_score >= 0.7:
            strengths.append("High capability match")
        elif score_card.capability_score < 0.3:
            weaknesses.append("Low capability match")
            concerns.append("May not meet functional requirements")

        if score_card.health_score >= 0.7:
            strengths.append("Healthy project maintenance")
        elif score_card.health_score < 0.3:
            weaknesses.append("Poor project health indicators")

        if score_card.ecosystem_score >= 0.7:
            strengths.append("Strong ecosystem presence")
        elif score_card.ecosystem_score < 0.3:
            weaknesses.append("Limited ecosystem adoption")

        if score_card.test_score >= 0.7:
            strengths.append("Excellent test performance")
        elif score_card.test_score < 0.3:
            weaknesses.append("Poor test results")
            concerns.append("Functional reliability is unproven")

        composite = score_card.composite_score
        if composite >= 70:
            summary = f"Strong candidate with composite score {composite:.1f}/100."
        elif composite >= 40:
            summary = f"Moderate candidate with composite score {composite:.1f}/100."
        else:
            summary = f"Weak candidate with composite score {composite:.1f}/100."

        use_cases = ["General purpose evaluation"] if not strengths else [
            f"Leverage: {strengths[0]}"
        ]

        return LLMAssessment(
            summary=summary,
            strengths=strengths,
            weaknesses=weaknesses,
            use_cases=use_cases,
            concerns=concerns,
        )
