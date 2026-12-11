"""Compare mode — compare multiple jobs against candidate pool."""

from __future__ import annotations

from ..core.models import ComparisonResult, JobDescription, Resume
from .engine import ScoringEngine


def compare_jobs(
    jobs: list[JobDescription],
    resumes: list[Resume],
    engine: ScoringEngine,
) -> ComparisonResult:
    """Compare multiple jobs against a pool of candidates.

    Computes score cards for each job and builds a comparison matrix.
    """
    result = ComparisonResult()

    # Build score matrix
    for job in jobs:
        job_title = job.title
        result.matrix[job_title] = {}

        # Compute score cards for this job
        score_cards = engine.compute_score_cards(resumes, {}, job)

        # Populate matrix
        for card in score_cards:
            result.matrix[job_title][card.display_name] = card.composite_score

        # Find best candidate for this job
        if score_cards:
            best_card = max(score_cards, key=lambda c: c.composite_score)
            result.best_per_job[job_title] = best_card.display_name

    # Find best job for each candidate
    candidate_names = set()
    for job_scores in result.matrix.values():
        candidate_names.update(job_scores.keys())

    for candidate in candidate_names:
        best_job = None
        best_score = -1.0
        for job_title, candidate_scores in result.matrix.items():
            score = candidate_scores.get(candidate, 0.0)
            if score > best_score:
                best_score = score
                best_job = job_title
        if best_job:
            result.best_job_per_candidate[candidate] = best_job

    return result
