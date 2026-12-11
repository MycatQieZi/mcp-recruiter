"""SQLite-backed candidate store for persisting discovery results."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ..registry.base import RawCandidate
from .enums import RegistrySource


class SQLiteCandidateStore:
    """Persist discovered candidates in a local SQLite database."""

    def __init__(self, db_path: str | Path = "./data/candidates.db"):
        self.db_path = str(db_path)
        self._ensure_tables()

    def _connect(self) -> sqlite3.Connection:
        """Return a new connection to the SQLite database."""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _ensure_tables(self) -> None:
        """Create tables if they do not exist yet."""
        # Ensure parent directory exists
        db_dir = Path(self.db_path).parent
        if db_dir and not db_dir.exists():
            db_dir.mkdir(parents=True, exist_ok=True)

        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS candidates (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT NOT NULL,
                    source TEXT NOT NULL,
                    identifier TEXT NOT NULL,
                    name TEXT NOT NULL,
                    data_json TEXT NOT NULL,
                    saved_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_candidates_run_id
                ON candidates (run_id)
                """
            )
            conn.commit()

    def save_candidates(self, candidates: list[RawCandidate], run_id: str) -> None:
        """Save a list of candidates associated with a run identifier."""
        saved_at = datetime.now(UTC).isoformat()

        with self._connect() as conn:
            rows = [
                (
                    run_id,
                    c.source.value,
                    c.identifier,
                    c.name,
                    json.dumps(self._serialize_candidate(c)),
                    saved_at,
                )
                for c in candidates
            ]
            conn.executemany(
                """
                INSERT INTO candidates (run_id, source, identifier, name, data_json, saved_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                rows,
            )
            conn.commit()

    def load_candidates(self, run_id: str) -> list[RawCandidate]:
        """Load all candidates from a specific run."""
        with self._connect() as conn:
            cursor = conn.execute(
                "SELECT source, data_json FROM candidates WHERE run_id = ?",
                (run_id,),
            )
            rows = cursor.fetchall()

        candidates: list[RawCandidate] = []
        for row in rows:
            source = RegistrySource(row["source"])
            data = json.loads(row["data_json"])
            candidates.append(self._deserialize_candidate(data, source))

        return candidates

    def list_runs(self) -> list[dict]:
        """List all stored runs with metadata."""
        with self._connect() as conn:
            cursor = conn.execute(
                """
                SELECT run_id, saved_at, COUNT(*) as candidate_count
                FROM candidates
                GROUP BY run_id
                ORDER BY saved_at DESC
                """
            )
            rows = cursor.fetchall()

        return [
            {
                "run_id": row["run_id"],
                "saved_at": row["saved_at"],
                "candidate_count": row["candidate_count"],
            }
            for row in rows
        ]

    def cleanup(self, keep_runs: int = 10) -> None:
        """Keep only the N most recent runs; delete the rest."""
        runs = self.list_runs()
        if len(runs) <= keep_runs:
            return

        run_ids_to_delete = [r["run_id"] for r in runs[keep_runs:]]

        with self._connect() as conn:
            placeholders = ",".join("?" for _ in run_ids_to_delete)
            conn.execute(
                f"DELETE FROM candidates WHERE run_id IN ({placeholders})",
                run_ids_to_delete,
            )
            conn.commit()

    @staticmethod
    def _serialize_candidate(c: RawCandidate) -> dict[str, Any]:
        """Serialize a RawCandidate to a JSON-compatible dict."""
        return {
            "source": c.source.value,
            "identifier": c.identifier,
            "name": c.name,
            "description": c.description,
            "url": c.url,
            "stars": c.stars,
            "language": c.language,
            "topics": c.topics,
            "last_updated": c.last_updated.isoformat() if c.last_updated else None,
            "open_issues": c.open_issues,
            "license": c.license,
            "raw_data": c.raw_data,
        }

    @staticmethod
    def _deserialize_candidate(data: dict[str, Any], source: RegistrySource) -> RawCandidate:
        """Deserialize a dict back into a RawCandidate."""
        lu = data.get("last_updated")
        if lu:
            try:
                lu = datetime.fromisoformat(lu)
            except (ValueError, TypeError):
                lu = None

        return RawCandidate(
            source=source,
            identifier=data.get("identifier", ""),
            name=data.get("name", ""),
            description=data.get("description", ""),
            url=data.get("url", ""),
            stars=data.get("stars", 0),
            language=data.get("language", ""),
            topics=data.get("topics", []),
            last_updated=lu,
            open_issues=data.get("open_issues", 0),
            license=data.get("license", ""),
            raw_data=data.get("raw_data", {}),
        )
