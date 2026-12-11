"""Internationalization (i18n) support for MCP Recruiter.

Provides a simple translation mechanism for user-facing strings.
Default language is Chinese (zh), with English (en) as alternative.
"""

from __future__ import annotations

from typing import Any

# Current language setting
_current_lang = "zh"

# Translation dictionaries
_TRANSLATIONS: dict[str, dict[str, str]] = {
    "zh": {
        # CLI messages
        "cli.welcome": "MCP 招聘系统 — 寻找最佳技术方案",
        "cli.loading_jd": "正在加载职位描述...",
        "cli.searching": "正在搜索候选人...",
        "cli.screening": "正在初试筛选...",
        "cli.testing": "正在进行笔试...",
        "cli.scoring": "正在综合评分...",
        "cli.generating_report": "正在生成报告...",
        "cli.done": "完成！",
        "cli.cancelled": "已取消",
        "cli.no_candidates": "未找到符合条件的候选人",

        # TUI prompts
        "tui.job_title": "职位名称",
        "tui.problem": "需求描述",
        "tui.required_caps": "必需能力",
        "tui.preferred_caps": "加分能力",
        "tui.hard_reqs": "硬性条件",
        "tui.top_n": "候选人数",
        "tui.scoring_preset": "评分策略",
        "tui.search_query": "搜索关键词",
        "tui.output_path": "保存路径",
        "tui.back": "输入 b 返回上一步，或按 Enter 继续",
        "tui.confirm": "确认生成此文件？",

        # Scoring presets
        "preset.balanced": "均衡 — 能力/健康/生态/测试 各占 25%",
        "preset.perf_first": "性能优先 — 测试表现占 50%",
        "preset.community_first": "社区优先 — 健康度和生态各占 30%",
        "preset.quick_scan": "快速筛选 — 能力匹配占 60%，适合海选阶段",

        # Report labels
        "report.title": "招聘评估报告",
        "report.rank": "排名",
        "report.candidate": "候选人",
        "report.composite": "综合得分",
        "report.capability": "能力匹配",
        "report.health": "项目健康",
        "report.ecosystem": "生态完善",
        "report.test": "测试表现",
        "report.strengths": "优势",
        "report.weaknesses": "不足",
        "report.summary": "总结",

        # Hard filter
        "filter.passed": "通过",
        "filter.failed": "未通过",
        "filter.stars": "Stars 数量不足",
        "filter.recency": "项目更新过于久远",
        "filter.tools": "工具数量不足",
        "filter.license": "缺少开源许可证",
    },
    "en": {
        # CLI messages
        "cli.welcome": "MCP Recruiter — Finding the Best Technical Solutions",
        "cli.loading_jd": "Loading job description...",
        "cli.searching": "Searching for candidates...",
        "cli.screening": "Screening candidates...",
        "cli.testing": "Running tests...",
        "cli.scoring": "Computing scores...",
        "cli.generating_report": "Generating report...",
        "cli.done": "Done!",
        "cli.cancelled": "Cancelled",
        "cli.no_candidates": "No candidates found matching criteria",

        # TUI prompts
        "tui.job_title": "Job Title",
        "tui.problem": "Problem Statement",
        "tui.required_caps": "Required Capabilities",
        "tui.preferred_caps": "Preferred Capabilities",
        "tui.hard_reqs": "Hard Requirements",
        "tui.top_n": "Top N Candidates",
        "tui.scoring_preset": "Scoring Preset",
        "tui.search_query": "Search Query",
        "tui.output_path": "Output Path",
        "tui.back": "Enter 'b' to go back, or press Enter to continue",
        "tui.confirm": "Confirm and generate this file?",

        # Scoring presets
        "preset.balanced": "Balanced — 25% each dimension",
        "preset.perf_first": "Performance First — 50% test score",
        "preset.community_first": "Community First — 30% health + ecosystem",
        "preset.quick_scan": "Quick Scan — 60% capability match",

        # Report labels
        "report.title": "Recruitment Assessment Report",
        "report.rank": "Rank",
        "report.candidate": "Candidate",
        "report.composite": "Composite",
        "report.capability": "Capability",
        "report.health": "Health",
        "report.ecosystem": "Ecosystem",
        "report.test": "Test",
        "report.strengths": "Strengths",
        "report.weaknesses": "Weaknesses",
        "report.summary": "Summary",

        # Hard filter
        "filter.passed": "Passed",
        "filter.failed": "Failed",
        "filter.stars": "Insufficient stars",
        "filter.recency": "Project not updated recently",
        "filter.tools": "Insufficient tools",
        "filter.license": "Missing open source license",
    },
}


def set_language(lang: str) -> None:
    """Set the current language."""
    global _current_lang  # noqa: PLW0603
    if lang in _TRANSLATIONS:
        _current_lang = lang


def get_language() -> str:
    """Get the current language."""
    return _current_lang


def t(key: str, **kwargs: Any) -> str:
    """Translate a key to the current language.

    Args:
        key: Translation key (e.g., "cli.welcome")
        **kwargs: Format parameters to substitute into the translation

    Returns:
        Translated string, or the key itself if not found
    """
    translations = _TRANSLATIONS.get(_current_lang, {})
    text = translations.get(key, key)
    if kwargs:
        try:
            text = text.format(**kwargs)
        except (KeyError, IndexError):
            pass
    return text


def available_languages() -> list[str]:
    """Return list of available language codes."""
    return list(_TRANSLATIONS.keys())
