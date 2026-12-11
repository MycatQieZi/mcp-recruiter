"""Security scorer — analyzes MCP tool parameters for security risks."""

from __future__ import annotations

import re

from ..core.models import Resume, SecurityAssessment

# Risk categories and the patterns that trigger them
_RISK_PATTERNS: dict[str, list[re.Pattern[str]]] = {
    "FILE_WRITE": [
        re.compile(r"write", re.I),
        re.compile(r"create_file", re.I),
        re.compile(r"delete", re.I),
        re.compile(r"remove", re.I),
        re.compile(r"append", re.I),
        re.compile(r"overwrite", re.I),
    ],
    "NETWORK_ACCESS": [
        re.compile(r"fetch", re.I),
        re.compile(r"http", re.I),
        re.compile(r"request", re.I),
        re.compile(r"download", re.I),
        re.compile(r"upload", re.I),
        re.compile(r"connect", re.I),
    ],
    "COMMAND_EXECUTION": [
        re.compile(r"exec", re.I),
        re.compile(r"run", re.I),
        re.compile(r"shell", re.I),
        re.compile(r"command", re.I),
        re.compile(r"spawn", re.I),
        re.compile(r"eval", re.I),
    ],
    "ENV_ACCESS": [
        re.compile(r"env", re.I),
        re.compile(r"secret", re.I),
        re.compile(r"token", re.I),
        re.compile(r"password", re.I),
        re.compile(r"credential", re.I),
        re.compile(r"api_key", re.I),
    ],
    "PRIVILEGED_OPS": [
        re.compile(r"sudo", re.I),
        re.compile(r"admin", re.I),
        re.compile(r"root", re.I),
        re.compile(r"chmod", re.I),
        re.compile(r"chown", re.I),
        re.compile(r"install", re.I),
    ],
}


def _classify_tool(name: str, parameters_schema: dict) -> list[str]:
    """Return the list of risk categories triggered by a tool."""
    triggered: list[str] = []
    for category, patterns in _RISK_PATTERNS.items():
        for pattern in patterns:
            if pattern.search(name):
                triggered.append(category)
                break
        else:
            # Also check parameter names for risky hints
            param_names = list(parameters_schema.keys()) if parameters_schema else []
            for param in param_names:
                for pattern in patterns:
                    if pattern.search(param):
                        triggered.append(category)
                        break
                else:
                    continue
                break
    return triggered


def score_security(resume: Resume) -> SecurityAssessment:
    """Analyze a resume's tools for security risks.

    Examines tool names and parameter schemas to identify risky tools.
    Returns a SecurityAssessment with risk_score (0-1, higher=riskier),
    risk_flags, safe_tools, and risky_tools.
    """
    safe_tools: list[str] = []
    risky_tools: list[str] = []
    all_flags: list[str] = []

    for tool in resume.tools_provided:
        categories = _classify_tool(tool.name, tool.parameters)
        if categories:
            risky_tools.append(tool.name)
            for cat in categories:
                flag = f"{tool.name}:{cat}"
                if flag not in all_flags:
                    all_flags.append(flag)
        else:
            safe_tools.append(tool.name)

    total = len(resume.tools_provided)
    risk_score = len(risky_tools) / total if total > 0 else 0.0

    return SecurityAssessment(
        risk_score=risk_score,
        risk_flags=all_flags,
        safe_tools=safe_tools,
        risky_tools=risky_tools,
    )
