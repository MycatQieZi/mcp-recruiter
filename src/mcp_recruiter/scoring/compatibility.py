"""Compatibility scoring — evaluate system compatibility."""

from __future__ import annotations

import subprocess
import sys
from dataclasses import dataclass

from ..core.models import Resume


@dataclass
class CompatibilityScore:
    """Compatibility score between candidate and current system."""

    python_version_match: float = 0.0  # 0-1
    node_version_match: float = 0.0  # 0-1
    os_compatible: list[str] = None  # type: ignore
    score: float = 0.0  # 0-1

    def __post_init__(self):
        if self.os_compatible is None:
            self.os_compatible = []


def score_compatibility(resume: Resume) -> CompatibilityScore:
    """Score compatibility between resume requirements and current system.

    Extracts version info from resume.raw_metadata:
    - engines: dict with python/node version requirements
    - requires_python: Python version specifier
    - classifiers: list of classifier strings

    Compares against current system versions.
    """
    metadata = resume.raw_metadata

    # Python version compatibility
    python_match = _check_python_version(metadata)

    # Node version compatibility
    node_match = _check_node_version(metadata)

    # OS compatibility
    os_compat = _check_os_compatibility(metadata)

    # Overall score (weighted average)
    overall = 0.4 * python_match + 0.3 * node_match + 0.3 * (1.0 if os_compat else 0.0)

    return CompatibilityScore(
        python_version_match=python_match,
        node_version_match=node_match,
        os_compatible=os_compat,
        score=overall,
    )


def _check_python_version(metadata: dict) -> float:
    """Check Python version compatibility."""
    current_version = f"{sys.version_info.major}.{sys.version_info.minor}"

    # Check engines.python
    engines = metadata.get("engines", {})
    if isinstance(engines, dict):
        python_req = engines.get("python", "")
        if python_req:
            return _version_matches(python_req, current_version)

    # Check requires_python
    requires_python = metadata.get("requires_python", "")
    if requires_python:
        return _version_matches(requires_python, current_version)

    # Check classifiers for Python version hints
    classifiers = metadata.get("classifiers", [])
    if isinstance(classifiers, list):
        for classifier in classifiers:
            if "Python ::" in classifier:
                # Extract version like "3.11" from "Programming Language :: Python :: 3.11"
                parts = classifier.split("::")
                if len(parts) >= 3:
                    version = parts[-1].strip()
                    if version == current_version:
                        return 1.0
                    # Partial match on major version
                    if version.split(".")[0] == current_version.split(".")[0]:
                        return 0.7

    # No version info found, assume compatible
    return 0.5


def _check_node_version(metadata: dict) -> float:
    """Check Node.js version compatibility."""
    # Check engines.node
    engines = metadata.get("engines", {})
    if isinstance(engines, dict):
        node_req = engines.get("node", "")
        if node_req:
            # Try to get current node version
            current_node = _get_current_node_version()
            if current_node:
                return _version_matches(node_req, current_node)
            # Can't determine current version, assume partial compatibility
            return 0.5

    # No node requirements found
    return 0.5


def _get_current_node_version() -> str | None:
    """Get current Node.js version via subprocess."""
    try:
        result = subprocess.run(
            ["node", "--version"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if result.returncode == 0:
            # Output is like "v20.10.0", strip the 'v'
            return result.stdout.strip().lstrip("v")
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
        pass
    return None


def _check_os_compatibility(metadata: dict) -> list[str]:
    """Check OS compatibility from metadata."""
    compatible = []

    # Check classifiers for OS hints
    classifiers = metadata.get("classifiers", [])
    if isinstance(classifiers, list):
        for classifier in classifiers:
            if "Operating System ::" in classifier:
                parts = classifier.split("::")
                if len(parts) >= 3:
                    os_name = parts[-1].strip()
                    compatible.append(os_name)

    # If no OS info, assume cross-platform
    if not compatible:
        compatible = ["Cross-platform"]

    return compatible


def _version_matches(requirement: str, version: str) -> float:
    """Check if version matches requirement string.

    Simple implementation supporting:
    - Exact: "3.11"
    - Range: ">=3.10", "<4.0", ">=3.10,<4.0"
    - Caret: "^3.10" (compatible with)
    """
    if not requirement or not version:
        return 0.5

    # Handle comma-separated constraints
    if "," in requirement:
        constraints = requirement.split(",")
        scores = [_version_matches(c.strip(), version) for c in constraints]
        return min(scores) if scores else 0.5

    # Handle caret notation
    if requirement.startswith("^"):
        req_version = requirement[1:].strip()
        req_parts = req_version.split(".")
        ver_parts = version.split(".")
        if req_parts[0] == ver_parts[0]:
            return 1.0
        return 0.0

    # Handle comparison operators
    if requirement.startswith(">="):
        req_version = requirement[2:].strip()
        return 1.0 if _compare_versions(version, req_version) >= 0 else 0.0
    elif requirement.startswith("<="):
        req_version = requirement[2:].strip()
        return 1.0 if _compare_versions(version, req_version) <= 0 else 0.0
    elif requirement.startswith(">"):
        req_version = requirement[1:].strip()
        return 1.0 if _compare_versions(version, req_version) > 0 else 0.0
    elif requirement.startswith("<"):
        req_version = requirement[1:].strip()
        return 1.0 if _compare_versions(version, req_version) < 0 else 0.0
    elif requirement.startswith("=="):
        req_version = requirement[2:].strip()
        return 1.0 if version == req_version else 0.0
    else:
        # Exact match
        return 1.0 if version == requirement else 0.0


def _compare_versions(v1: str, v2: str) -> int:
    """Compare two version strings. Returns -1, 0, or 1."""
    try:
        parts1 = [int(x) for x in v1.split(".")]
        parts2 = [int(x) for x in v2.split(".")]

        # Pad to same length
        max_len = max(len(parts1), len(parts2))
        parts1.extend([0] * (max_len - len(parts1)))
        parts2.extend([0] * (max_len - len(parts2)))

        for p1, p2 in zip(parts1, parts2):
            if p1 < p2:
                return -1
            elif p1 > p2:
                return 1
        return 0
    except (ValueError, AttributeError):
        return 0
