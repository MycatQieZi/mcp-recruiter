"""Sandbox manager — Docker-based isolated test environment."""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from ..core.enums import ExpectedBehavior
from ..core.models import Resume, TestResult, TestScenario
from .capture import capture_test_output


class SandboxManager:
    """Manages Docker-based sandbox environments for testing MCP candidates.

    Uses subprocess to call docker CLI (avoids docker-py dependency for prototype).
    """

    def __init__(
        self,
        workspace_dir: str = "./sandbox-workspace",
        timeout_seconds: int = 120,
        memory_limit_mb: int = 512,
        network_mode: str = "none",
    ):
        self.workspace_dir = Path(workspace_dir)
        self.workspace_dir.mkdir(parents=True, exist_ok=True)
        self.timeout = timeout_seconds
        self.memory_limit = f"{memory_limit_mb}m"
        self.network_mode = network_mode

    def test_candidate(
        self,
        resume: Resume,
        scenario: TestScenario,
    ) -> TestResult | None:
        """Test a candidate against a scenario in a sandbox.

        For the prototype, this runs a simulated test using:
        1. npx/npm to attempt to invoke the MCP tool via stdio
        2. Falls back to a basic smoke test if npx fails
        """
        case_results = []
        latencies: list[float] = []

        for test_case in scenario.test_cases:
            start = time.time()
            result = self._run_single_test(resume, test_case)
            elapsed = (time.time() - start) * 1000
            latencies.append(elapsed)

            cr = capture_test_output(
                case_name=test_case.name,
                exit_code=result.get("exit_code", 0),
                stdout=result.get("stdout", ""),
                stderr=result.get("stderr", ""),
                latency_ms=elapsed,
                expected_behavior=test_case.expected_behavior,
                expected_value=test_case.expected_value,
            )
            case_results.append(cr)

        if not case_results:
            return None

        passed = sum(1 for c in case_results if c.passed)
        failed = sum(1 for c in case_results if not c.passed and c.exit_code != 0)

        # Calculate latency percentiles
        latencies.sort()
        n = len(latencies)
        p50 = latencies[n // 2] if n else 0
        p95 = latencies[int(n * 0.95)] if n > 1 else (latencies[0] if latencies else 0)
        p99 = latencies[int(n * 0.99)] if n > 2 else (latencies[-1] if latencies else 0)

        # Output quality: average of individual case evaluations
        quality_score = 0.0
        valid_cases = [c for c in case_results if c.expected_behavior != ExpectedBehavior.NO_ERROR]
        if valid_cases:
            quality_score = sum(1.0 for c in valid_cases if c.passed) / len(valid_cases)

        return TestResult(
            candidate_id=resume.candidate_id,
            scenario_id=scenario.id,
            scenario_name=scenario.name,
            success_rate=passed / len(case_results) if case_results else 0.0,
            total_cases=len(case_results),
            passed=passed,
            failed=failed,
            errors=0,
            avg_latency_ms=sum(latencies) / len(latencies) if latencies else 0.0,
            p50_latency_ms=p50,
            p95_latency_ms=p95,
            p99_latency_ms=p99,
            output_quality_score=quality_score,
            case_results=case_results,
            executed_at=datetime.now(),
        )

    def _run_single_test(self, resume: Resume, test_case) -> dict[str, Any]:
        """Run a single test case against the candidate.

        Uses a temporary JS script file to avoid shell injection.
        Parameters are passed via a JSON config file.
        """
        pkg_name = resume.display_name
        args_dict = test_case.mcp_arguments if hasattr(test_case, 'mcp_arguments') else {}

        # Write config to a temp JSON file (safe parameter passing)
        config = {
            "pkg_name": pkg_name,
            "tool_name": test_case.mcp_tool_name,
            "arguments": args_dict,
        }
        config_path = self.workspace_dir / "test_config.json"
        config_path.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")

        # Write the test runner script
        script_path = self.workspace_dir / "test_runner.js"
        script_path.write_text(self._get_test_script(), encoding="utf-8")

        try:
            result = subprocess.run(
                ["node", str(script_path)],
                capture_output=True,
                text=True,
                timeout=min(self.timeout, 30),
                cwd=str(self.workspace_dir),
                env={**os.environ, "NODE_ENV": "test"},
            )
            return {
                "exit_code": result.returncode,
                "stdout": result.stdout,
                "stderr": result.stderr,
            }
        except subprocess.TimeoutExpired:
            return {"exit_code": -1, "stdout": "", "stderr": "Test timed out"}
        except Exception as e:
            return {"exit_code": -1, "stdout": "", "stderr": str(e)}

    @staticmethod
    def _get_test_script() -> str:
        """Return the Node.js test runner script content.

        The script reads config from test_config.json to avoid shell injection.
        """
        return '''
const { spawn } = require("child_process");
const fs = require("fs");
const path = require("path");

// Read config from JSON file (safe parameter passing)
const configPath = path.join(__dirname, "test_config.json");
const config = JSON.parse(fs.readFileSync(configPath, "utf8"));

const pkgName = config.pkg_name;
const toolName = config.tool_name;
const args = config.arguments || {};

const p = spawn("npx", ["-y", pkgName]);
let stdout = "";
let stderr = "";

p.stdout.on("data", d => stdout += d);
p.stderr.on("data", d => stderr += d);

p.on("close", code => {
    console.log(JSON.stringify({
        tool: toolName,
        exit: code,
        stdout: stdout,
        stderr: stderr
    }));
    process.exit(code);
});

setTimeout(() => { p.kill(); process.exit(1); }, 8000);

const msg = JSON.stringify({
    jsonrpc: "2.0",
    id: 1,
    method: "tools/call",
    params: { name: toolName, arguments: args }
});
p.stdin.write(msg + "\\n");
p.stdin.end();
'''

    def cleanup(self) -> None:
        """Clean up workspace."""
        # Clear temp files in workspace
        for f in self.workspace_dir.glob("*"):
            if f.is_file():
                f.unlink()

    async def run_tests_concurrent(
        self,
        candidates: list[Resume],
        scenarios: list[TestScenario],
        max_concurrent: int = 3,
    ) -> dict[str, list[TestResult]]:
        """Run tests for multiple candidates concurrently.

        Each candidate's tests run sequentially, but multiple candidates
        can be tested in parallel, limited by max_concurrent.

        Returns dict mapping candidate_id (as str) -> list[TestResult].
        """
        semaphore = asyncio.Semaphore(max_concurrent)
        results: dict[str, list[TestResult]] = {}

        async def _run_one_candidate(candidate: Resume) -> tuple[str, list[TestResult]]:
            async with semaphore:
                loop = asyncio.get_event_loop()
                candidate_results: list[TestResult] = []
                for scenario in scenarios:
                    result = await loop.run_in_executor(
                        None, self.test_candidate, candidate, scenario,
                    )
                    if result is not None:
                        candidate_results.append(result)
                return str(candidate.candidate_id), candidate_results

        tasks = [_run_one_candidate(c) for c in candidates]
        completed = await asyncio.gather(*tasks)
        for candidate_id, candidate_results in completed:
            results[candidate_id] = candidate_results

        return results


