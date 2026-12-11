"""Run summary persistence — track pipeline execution history."""

from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path
from uuid import UUID, uuid4

from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


class PipelineRunSummary(BaseModel):
    """Summary of a single pipeline execution."""

    run_id: UUID = Field(default_factory=uuid4)
    timestamp: datetime = Field(default_factory=datetime.now)
    job_title: str
    search_queries: list[str] = Field(default_factory=list)
    candidate_count: int = 0
    top_candidates: list[str] = Field(default_factory=list)
    report_path: str = ""
    duration_seconds: float = 0.0


class RunSummaryStore:
    """Store and retrieve pipeline run summaries."""

    def __init__(self, storage_dir: str | Path = ".mcp_recruiter/runs"):
        """Initialize store with storage directory."""
        self.storage_dir = Path(storage_dir)
        self.storage_dir.mkdir(parents=True, exist_ok=True)

    def save(self, summary: PipelineRunSummary) -> Path:
        """Save a run summary to disk.

        Returns the path to the saved file.
        """
        filename = f"{summary.run_id}.json"
        filepath = self.storage_dir / filename

        data = summary.model_dump(mode="json")
        filepath.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

        logger.info(f"Saved run summary to {filepath}")
        return filepath

    def load(self, run_id: UUID) -> PipelineRunSummary | None:
        """Load a specific run summary by ID."""
        filepath = self.storage_dir / f"{run_id}.json"
        if not filepath.exists():
            return None

        data = json.loads(filepath.read_text(encoding="utf-8"))
        return PipelineRunSummary.model_validate(data)

    def list_recent(self, limit: int = 10) -> list[PipelineRunSummary]:
        """List recent run summaries, sorted by timestamp descending."""
        summaries = []

        for filepath in self.storage_dir.glob("*.json"):
            try:
                data = json.loads(filepath.read_text(encoding="utf-8"))
                summary = PipelineRunSummary.model_validate(data)
                summaries.append(summary)
            except (json.JSONDecodeError, ValueError) as e:
                logger.warning(f"Failed to load {filepath}: {e}")

        # Sort by timestamp descending
        summaries.sort(key=lambda s: s.timestamp, reverse=True)
        return summaries[:limit]
