"""Phase 3 tests: Docker Hub source and SQLite candidate store."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from mcp_recruiter.core.enums import RegistrySource
from mcp_recruiter.core.sqlite_store import SQLiteCandidateStore
from mcp_recruiter.registry.base import RawCandidate
from mcp_recruiter.registry.docker_hub_source import DockerHubSource

# ---------------------------------------------------------------------------
# DockerHubSource tests
# ---------------------------------------------------------------------------


class TestDockerHubSource:
    """Tests for the Docker Hub registry source."""

    def test_instantiation(self) -> None:
        """DockerHubSource can be instantiated."""
        source = DockerHubSource()
        assert source is not None

    def test_source_type(self) -> None:
        """DockerHubSource reports the correct source type."""
        source = DockerHubSource()
        assert source.source_type == RegistrySource.DOCKER_HUB

    def test_source_type_value(self) -> None:
        """The enum value is 'docker_hub'."""
        assert RegistrySource.DOCKER_HUB.value == "docker_hub"

    def test_rate_limit_info(self) -> None:
        """rate_limit_info returns a dict with a note."""
        source = DockerHubSource()
        info = source.rate_limit_info()
        assert isinstance(info, dict)
        assert "note" in info


# ---------------------------------------------------------------------------
# SQLiteCandidateStore tests
# ---------------------------------------------------------------------------


def _make_candidate(
    name: str = "test-server",
    identifier: str = "test/test-server",
    source: RegistrySource = RegistrySource.DOCKER_HUB,
    stars: int = 10,
) -> RawCandidate:
    """Helper to build a RawCandidate for testing."""
    return RawCandidate(
        source=source,
        identifier=identifier,
        name=name,
        description="A test MCP server",
        url=f"https://example.com/{name}",
        stars=stars,
        language="Python",
        topics=["mcp", "test"],
        last_updated=datetime(2025, 1, 15, 12, 0, 0),
        raw_data={"extra": "data"},
    )


class TestSQLiteCandidateStore:
    """Tests for the SQLite-backed candidate store."""

    def _tmp_store(self, tmp_path: Path) -> SQLiteCandidateStore:
        """Create a store backed by a temp file."""
        db_file = tmp_path / "test_candidates.db"
        return SQLiteCandidateStore(db_path=str(db_file))

    def test_save_and_load_roundtrip(self, tmp_path: Path) -> None:
        """Candidates survive a save/load roundtrip with all fields intact."""
        store = self._tmp_store(tmp_path)
        candidates = [
            _make_candidate(name="server-a", identifier="org/server-a", stars=5),
            _make_candidate(name="server-b", identifier="org/server-b", stars=20),
        ]

        store.save_candidates(candidates, run_id="run-001")
        loaded = store.load_candidates("run-001")

        assert len(loaded) == 2

        # Verify fields survived serialization
        by_name = {c.name: c for c in loaded}
        a = by_name["server-a"]
        assert a.identifier == "org/server-a"
        assert a.source == RegistrySource.DOCKER_HUB
        assert a.stars == 5
        assert a.description == "A test MCP server"
        assert a.url == "https://example.com/server-a"
        assert a.language == "Python"
        assert a.topics == ["mcp", "test"]
        assert a.last_updated == datetime(2025, 1, 15, 12, 0, 0)
        assert a.raw_data == {"extra": "data"}

    def test_load_nonexistent_run_returns_empty(self, tmp_path: Path) -> None:
        """Loading a run that does not exist returns an empty list."""
        store = self._tmp_store(tmp_path)
        result = store.load_candidates("does-not-exist")
        assert result == []

    def test_list_runs(self, tmp_path: Path) -> None:
        """list_runs returns metadata for each saved run."""
        store = self._tmp_store(tmp_path)

        store.save_candidates([_make_candidate(name="a")], run_id="run-1")
        store.save_candidates(
            [_make_candidate(name="b"), _make_candidate(name="c")],
            run_id="run-2",
        )

        runs = store.list_runs()
        assert len(runs) == 2

        run_ids = {r["run_id"] for r in runs}
        assert run_ids == {"run-1", "run-2"}

        # Most recent run should be first
        assert runs[0]["run_id"] == "run-2"
        assert runs[0]["candidate_count"] == 2
        assert runs[1]["run_id"] == "run-1"
        assert runs[1]["candidate_count"] == 1

    def test_cleanup_keeps_recent_runs(self, tmp_path: Path) -> None:
        """cleanup removes older runs beyond the keep_runs limit."""
        store = self._tmp_store(tmp_path)

        # Create 5 runs with 1 candidate each
        for i in range(5):
            store.save_candidates(
                [_make_candidate(name=f"srv-{i}")],
                run_id=f"run-{i:03d}",
            )

        assert len(store.list_runs()) == 5

        # Keep only the 2 most recent
        store.cleanup(keep_runs=2)

        remaining = store.list_runs()
        assert len(remaining) == 2

        # The 2 most recent should be run-004 and run-003
        remaining_ids = {r["run_id"] for r in remaining}
        assert remaining_ids == {"run-003", "run-004"}

    def test_cleanup_noop_when_under_limit(self, tmp_path: Path) -> None:
        """cleanup does nothing when runs are within the limit."""
        store = self._tmp_store(tmp_path)

        store.save_candidates([_make_candidate(name="x")], run_id="run-a")
        store.cleanup(keep_runs=10)

        runs = store.list_runs()
        assert len(runs) == 1

    def test_auto_creates_parent_directory(self, tmp_path: Path) -> None:
        """Store creates parent directories if they don't exist."""
        nested = tmp_path / "sub" / "dir" / "candidates.db"
        store = SQLiteCandidateStore(db_path=str(nested))
        assert nested.exists()
        # Should be usable
        store.save_candidates([_make_candidate()], run_id="r1")
        assert len(store.load_candidates("r1")) == 1
