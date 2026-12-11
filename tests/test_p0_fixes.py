"""Regression tests for the 4 P0 fixes.

These tests verify that the P0 bugs identified in the code review are fixed.
Run with: pytest tests/test_p0_fixes.py
"""

from __future__ import annotations

import ast
import importlib
import textwrap


# ── P0-1: sandbox/manager.py must import json at module top ──────────


class TestP0_1_JsonImport:
    """Verify that `import json` is at the top of sandbox/manager.py,
    not at the bottom, so json.dumps() in _run_single_test works."""

    def test_json_import_is_at_top(self):
        """The first `import json` must appear before any function/class def."""
        src = ast.parse(
            open("src/mcp_recruiter/sandbox/manager.py").read()
        )
        # Find the first Import node
        import_nodes = [
            n for n in ast.walk(src)
            if isinstance(n, ast.Import) and any(a.name == "json" for a in n.names)
        ]
        assert len(import_nodes) >= 1, "import json not found in manager.py"

        first_import_line = import_nodes[0].lineno

        # Find first function/class definition
        func_lines = [
            n.lineno for n in ast.iter_child_nodes(src)
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
        ]
        if func_lines:
            first_def_line = min(func_lines)
            assert first_import_line < first_def_line, (
                f"import json (line {first_import_line}) must be before "
                f"first definition (line {first_def_line})"
            )

    def test_no_trailing_import_json(self):
        """There should be no `import json` after the last function definition."""
        src = open("src/mcp_recruiter/sandbox/manager.py").read()
        lines = src.splitlines()

        # Find last non-empty, non-comment line
        last_code_line = 0
        for i, line in enumerate(lines, 1):
            stripped = line.strip()
            if stripped and not stripped.startswith("#"):
                last_code_line = i

        # Check: no `import json` in the last 5 lines
        tail = "\n".join(lines[-5:])
        assert "import json" not in tail, (
            "Redundant `import json` found at end of file — should be removed"
        )


# ── P0-2: aggregator._ttl_for_source covers all RegistrySource values ──


class TestP0_2_TtlMapping:
    """Verify _ttl_for_source handles all RegistrySource enum members
    without KeyError."""

    def test_all_sources_have_ttl(self):
        """Every RegistrySource value must have a TTL mapping."""
        # Import the enum
        import sys
        sys.path.insert(0, "src")
        from mcp_recruiter.core.enums import RegistrySource

        # We test the logic directly by reading the source
        # (since we can't import the full module without deps)
        src = open("src/mcp_recruiter/registry/aggregator.py").read()

        # Verify all enum values appear in _ttl_for_source
        for member in RegistrySource:
            assert f"RS.{member.name}" in src or member.value in src, (
                f"RegistrySource.{member.name} ({member.value}) "
                f"missing from _ttl_for_source mapping"
            )

    def test_ttl_uses_get_with_default(self):
        """_ttl_for_source should use .get() with a default, not direct indexing."""
        src = open("src/mcp_recruiter/registry/aggregator.py").read()

        # Find the _ttl_for_source method
        assert ".get(source_type" in src or ".get(RS." in src, (
            "_ttl_for_source should use dict.get() with default fallback, "
            "not direct dict[key] indexing"
        )

        # Verify no direct indexing pattern like }[source_type]
        assert "}[source_type]" not in src, (
            "_ttl_for_source still uses direct indexing — "
            "will KeyError on unknown source types"
        )


# ── P0-3: pipeline uses single asyncio.run() ──────────────────────────


class TestP0_3_SingleAsyncioRun:
    """Verify _run_pipeline uses a single asyncio.run() call for the
    search phase, not multiple conflicting calls."""

    def test_single_asyncio_run_in_pipeline(self):
        """_run_pipeline should have exactly one asyncio.run() call."""
        src = open("src/mcp_recruiter/cli/pipeline.py").read()
        tree = ast.parse(src)

        # Find _run_pipeline function
        run_pipeline_fn = None
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if node.name == "_run_pipeline":
                    run_pipeline_fn = node
                    break

        assert run_pipeline_fn is not None, "_run_pipeline function not found"

        # Count asyncio.run() calls within _run_pipeline
        run_calls = [
            n for n in ast.walk(run_pipeline_fn)
            if isinstance(n, ast.Call)
            and isinstance(n.func, ast.Attribute)
            and n.func.attr == "run"
            and isinstance(n.func.value, ast.Name)
            and n.func.value.id == "asyncio"
        ]
        assert len(run_calls) == 1, (
            f"_run_pipeline should have exactly 1 asyncio.run() call, "
            f"found {len(run_calls)}"
        )

    def test_run_search_phase_helper_exists(self):
        """_run_search_phase async helper must exist and consolidate the
        three async operations."""
        src = open("src/mcp_recruiter/cli/pipeline.py").read()
        tree = ast.parse(src)

        # Find _run_search_phase
        found = False
        for node in ast.walk(tree):
            if isinstance(node, ast.AsyncFunctionDef) and node.name == "_run_search_phase":
                found = True
                break

        assert found, (
            "_run_search_phase async helper not found — "
            "the three async operations should be consolidated into it"
        )


# ── P0-4: screening uses JD-configured weights, not hardcoded ─────────


class TestP0_4_WeightsFromJD:
    """Verify the initial screening scoring uses job.scoring_weights
    instead of hardcoded 0.5/0.25/0.25."""

    def test_no_hardcoded_weights_in_screening(self):
        """The screening section must not contain `cap * 0.5 + health * 0.25`."""
        src = open("src/mcp_recruiter/cli/pipeline.py").read()

        # The old hardcoded pattern
        assert "cap * 0.5" not in src, (
            "Hardcoded weight `cap * 0.5` still present in pipeline.py — "
            "should use job.scoring_weights.capability"
        )
        assert "health * 0.25" not in src, (
            "Hardcoded weight `health * 0.25` still present in pipeline.py — "
            "should use job.scoring_weights.health"
        )

    def test_weights_reference_present(self):
        """The screening section should reference weights from job config."""
        src = open("src/mcp_recruiter/cli/pipeline.py").read()

        # Should reference job.scoring_weights or weights.capability etc.
        assert "weights.capability" in src, (
            "Screening should use weights.capability from job.scoring_weights"
        )
        assert "weights.health" in src, (
            "Screening should use weights.health from job.scoring_weights"
        )
        assert "weights.ecosystem" in src, (
            "Screening should use weights.ecosystem from job.scoring_weights"
        )
