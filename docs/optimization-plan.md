# MCP Recruiter 全面优化与功能补充方案

> 基于 2026-12-11 对 `src/mcp_recruiter/` 全部模块、`examples/`、`site/index.html`、`pyproject.toml`、`README.md` 的逐文件审查。
> 审查时 ruff/pytest 均未安装，无 tests 目录；以下结论全部来自代码阅读。

---

## 一、现状评估

### 1.1 架构总览

项目采用分层架构，模块划分清晰：

```
CLI 层 (cli/) → 核心层 (core/) → 业务层 (registry/ screening/ sandbox/ scoring/ reporting/)
                                       ↕
                                  扩展层 (extensions/)
```

**优点：**
- 招聘隐喻贯穿始终，领域模型（JD → Resume → ScoreCard → Report）语义清晰
- Pydantic v2 模型定义完整，类型覆盖较好
- 多源搜索（GitHub / npm / PyPI / MCP Hub / Awesome List / Web Search）已实现，数据源丰富
- LLM 辅助（JD 生成 + 搜索查询扩展）设计合理，有 fallback 降级
- HTML 报告模板（Jinja2 + Chart.js）视觉效果专业

**不足：**
- 核心流程串联存在多处运行时缺陷（详见 P0）
- 评分逻辑分散在 soft_scorer / engine / pipeline 三处，有重复和不一致
- 扩展机制（ExtensionRegistry）已定义但未接入主流程
- 零测试覆盖，无 CI，无结构化日志

### 1.2 核心流程评估

| 阶段 | 实现完整度 | 主要问题 |
|------|-----------|---------|
| 需求定义 (JD) | ★★★★☆ | TUI 体验尚可，LLM 生成有 fallback；但 YAML 输出无 schema 校验 |
| 海选 (Registry) | ★★★☆☆ | 多源搜索已实现，但 aggregator 的 TTL 映射不完整，会 KeyError |
| 初试 (Screening) | ★★★☆☆ | 硬过滤可用；软评分与 scoring/engine.py 重复，pipeline 中权重硬编码 |
| 笔试 (Sandbox) | ★★☆☆☆ | manager.py 有 import 缺失导致 NameError；shell 命令拼接有注入风险 |
| 终面 (Report) | ★★★★☆ | 终端 + HTML 双输出；HTML 依赖 CDN 不能离线查看 |

### 1.3 数据模型评估

- `models.py` 定义完备，UUID / datetime / 嵌套模型均合理
- `ScoreWeights` 的 `model_post_init` 用 preset 覆盖手动值是好的设计
- 缺失：无 `CandidateProfile`（聚合多次搜索结果的候选人画像）、无 `PipelineRun`（一次运行的完整上下文）

### 1.4 配置评估

- `AppConfig` 字段全面，但 `load_config()` 不读环境变量，`github_token` / `openai_api_key` 实际依赖 `LLMClient` 和 `GitHubSource` 内部读 `os.environ`
- 配置文件优先级不清晰：CLI 参数 > 环境变量 > 配置文件 > 默认值 这条链未实现
- 无配置 schema 校验（如 `sandbox_network_mode` 可以是任意字符串）

---

## 二、问题与优化点

### P0 — 阻塞 / 运行时缺陷

#### P0-1: sandbox/manager.py 缺少 `import json`（运行时 NameError）

**文件：** `src/mcp_recruiter/sandbox/manager.py`
**问题：** 第 117 行 `json.dumps(test_case.mcp_arguments)` 使用了 `json`，但 import 语句写在文件末尾第 174 行（`import json  # at top already, but needed`）。Python 执行到第 117 行时 `json` 未定义，会抛出 `NameError`。
**影响：** 所有沙盒测试用例都会崩溃，"笔试"阶段完全不可用。
**改法：** 将 `import json` 移到文件顶部（第 5 行附近），删除末尾的冗余 import。
**涉及文件：** `src/mcp_recruiter/sandbox/manager.py`

#### P0-2: aggregator._ttl_for_source 不支持 PYPI / WEB_SEARCH / AWESOME（KeyError）

**文件：** `src/mcp_recruiter/registry/aggregator.py` 第 168-169 行
**问题：** `_ttl_for_source` 只映射了 `GITHUB / NPM / MCP_HUB`，但 `search_with_variants` 中会传入 `RS.PYPI / RS.WEB_SEARCH / RS.AWESOME`，调用 `self._ttl_for_source(source_type)` 时抛出 `KeyError`。注意：`search_with_variants` 本身不直接调用 `_ttl_for_source`，但 `search()` 方法会——如果先走 `search()` 的缓存路径就会崩溃。
**影响：** 涉及 PYPI/WEB/AWESOME 源的缓存写入会失败。
**改法：** 补全映射：`RS.PYPI: 21600, RS.WEB_SEARCH: 43200, RS.AWESOME: 86400`。
**涉及文件：** `src/mcp_recruiter/registry/aggregator.py`

#### P0-3: pipeline 中多次 `asyncio.run()` 可能冲突

**文件：** `src/mcp_recruiter/cli/pipeline.py` 第 173/177/182 行
**问题：** 连续三次 `asyncio.run()` 分别执行查询扩展、多源搜索、fallback 搜索。在某些环境（Jupyter、已有事件循环）中第二次 `asyncio.run()` 会报 `RuntimeError: asyncio.run() cannot be called from a running event loop`。
**影响：** 在特定运行环境下流程中断。
**改法：** 合并为一个 `asyncio.run()` 调用，内部用 `await` 串联；或使用 `asyncio.new_event_loop()` 显式管理。
**涉及文件：** `src/mcp_recruiter/cli/pipeline.py`

#### P0-4: pipeline 初试评分权重硬编码，忽略 JD 配置

**文件：** `src/mcp_recruiter/cli/pipeline.py` 第 233 行
**问题：** `composite = cap * 0.5 + health * 0.25 + eco * 0.25` 硬编码了权重，完全忽略了 `job.scoring_weights` 中用户配置的 preset 或自定义权重。而 `scoring/engine.py` 的 `ScoringEngine` 正确使用了 `job.scoring_weights`。
**影响：** 用户在 JD 中设置的评分策略（balanced / perf_first / community_first 等）在初试阶段完全无效，只有终面阶段才生效。两个阶段的评分逻辑不一致。
**改法：** 初试阶段也使用 `job.scoring_weights` 的 `capability / health / ecosystem` 字段计算 composite；或直接复用 `ScoringEngine`。
**涉及文件：** `src/mcp_recruiter/cli/pipeline.py`

---

### P1 — 重要问题

#### P1-1: 零测试覆盖

**问题：** 项目无 `tests/` 目录，无任何单元/集成测试。评分算法、过滤器、模型解析、缓存逻辑等核心逻辑完全依赖人工验证。
**影响：** 每次改动都有回归风险；P0 级别的 bug（如 P0-1）说明代码从写完到审查时从未被执行过。
**改法：**
- 创建 `tests/` 目录，优先覆盖：
  - `tests/test_models.py` — Pydantic 模型序列化/反序列化
  - `tests/test_hard_filter.py` — 硬过滤逻辑
  - `tests/test_soft_scorer.py` — 评分函数边界值
  - `tests/test_scoring_engine.py` — 综合评分与排名
  - `tests/test_cache.py` — 缓存 TTL 过期
  - `tests/test_resume_builder.py` — 简历构建
  - `tests/test_normalizers.py` — 归一化函数
- 使用 pytest + pytest-asyncio
- 目标：核心评分/过滤逻辑 80%+ 覆盖率

**涉及文件：** 新增 `tests/` 目录及文件

#### P1-2: 沙盒命令拼接存在注入风险

**文件：** `src/mcp_recruiter/sandbox/manager.py` 第 142-164 行
**问题：** `_build_test_command` 通过字符串拼接构建 shell 命令，虽然有简单的引号转义，但 `pkg_name` 来自外部搜索结果（`resume.display_name`），恶意构造的包名可能逃逸。
**影响：** 安全风险——在用户机器上执行任意命令。
**改法：**
- 方案 A：将测试脚本写入临时 `.js` 文件，用 `node script.js` 执行，参数通过 JSON 传递
- 方案 B：使用 `subprocess.run([...], shell=False)` 传参数列表而非拼接字符串
- 方案 C（长期）：真正实现 Docker 隔离

**涉及文件：** `src/mcp_recruiter/sandbox/manager.py`

#### P1-3: 评分逻辑分散且重复

**问题：** 评分相关代码分布在三个地方：
1. `screening/soft_scorer.py` — `score_capability / score_health / score_ecosystem`
2. `scoring/engine.py` — `ScoringEngine` 调用上述函数 + 计算 test 维度
3. `scoring/factors.py` — 定义了独立的 factor 函数（`factor_stars / factor_recency` 等），但从未被 engine 或 pipeline 引用

`soft_scorer.py` 和 `factors.py` 中存在功能重叠（如 `factor_recency` 与 `score_health` 中的 recency 计算逻辑相同）。

**影响：** 维护困难，修改评分逻辑需要同步多处。
**改法：**
- 统一评分入口：`ScoringEngine` 作为唯一评分入口
- `factors.py` 的 factor 函数作为 engine 的可插拔因子，被 engine 调用
- `soft_scorer.py` 的函数保留为 engine 内部实现细节，不对外暴露
- pipeline.py 中不再直接调用 `soft_scorer`，改为调用 `ScoringEngine`

**涉及文件：** `src/mcp_recruiter/scoring/engine.py`, `src/mcp_recruiter/scoring/factors.py`, `src/mcp_recruiter/screening/soft_scorer.py`, `src/mcp_recruiter/cli/pipeline.py`

#### P1-4: ExtensionRegistry 未接入主流程

**文件：** `src/mcp_recruiter/extensions/registry.py`
**问题：** `ExtensionRegistry` 已定义了注册/获取 handler 的机制，但 `pipeline.py` 和 `resume_builder.py` 从未使用它。`resume_builder.py` 直接硬编码了 source → handler 的映射。
**影响：** 扩展机制形同虚设，新增 CandidateType 需要修改核心代码。
**改法：**
- 在 pipeline 初始化时创建 `ExtensionRegistry` 实例
- `resume_builder.build_resume()` 改为通过 registry 查找 handler
- 支持通过 entry_points 自动发现第三方 handler

**涉及文件：** `src/mcp_recruiter/extensions/registry.py`, `src/mcp_recruiter/screening/resume_builder.py`, `src/mcp_recruiter/cli/pipeline.py`

#### P1-5: 无结构化日志

**问题：** 全项目使用 `print()` 输出信息（aggregator 中 `print(f"[warn] ...")`、test_runner 中 `print(f"[error] ...")`），无法控制日志级别、无法输出到文件、无法在生产环境中关闭。
**影响：** 调试困难，无法区分正常输出和错误信息。
**改法：**
- 引入 Python 标准 `logging` 模块
- 创建 `core/logging.py` 配置 logger
- 所有 `print()` 改为 `logger.debug/info/warning/error`
- CLI 层通过 `--verbose` 控制日志级别

**涉及文件：** 全局替换，新增 `src/mcp_recruiter/core/logging.py`

#### P1-6: 配置不读环境变量

**文件：** `src/mcp_recruiter/core/config.py`
**问题：** `AppConfig` 的 `github_token` / `openai_api_key` 默认为空字符串。虽然 `LLMClient` 和 `GitHubSource` 内部会 fallback 到 `os.environ`，但 `load_config()` 本身不读环境变量，导致配置优先级混乱。
**影响：** 用户配置了环境变量但 config 文件中没有对应字段时，行为不直观。
**改法：**
- `AppConfig` 的字段使用 `Field(default_factory=lambda: os.environ.get("GITHUB_TOKEN", ""))`
- 或在 `load_config()` 中合并环境变量
- 优先级：CLI 参数 > 配置文件 > 环境变量 > 默认值

**涉及文件：** `src/mcp_recruiter/core/config.py`

---

### P2 — 一般问题

#### P2-1: LLM 客户端无重试机制

**文件：** `src/mcp_recruiter/core/llm_client.py`
**问题：** `_chat_completion` 单次请求失败即抛异常，无重试。OpenAI API 的 429/500/503 错误通常是暂时性的。
**改法：** 添加指数退避重试（3 次），可用 `tenacity` 库或手写。
**工作量：** 0.5 天

#### P2-2: AwesomeListSource 串行请求 GitHub API

**文件：** `src/mcp_recruiter/registry/awesome_list_source.py` 第 150-183 行
**问题：** `_enrich_github_stars` 对每个 GitHub 仓库串行请求 API。30 个候选 × 1 秒/请求 = 30 秒。
**改法：** 使用 `asyncio.gather` 并发请求，加信号量限制并发数（如 5）。
**工作量：** 0.5 天

#### P2-3: HTML 报告依赖 CDN，不能离线查看

**文件：** `src/mcp_recruiter/reporting/templates/report.html.j2` 第 7 行
**问题：** Chart.js 从 `cdn.jsdelivr.net` 加载，离线环境无法渲染图表。
**改法：** 将 Chart.js 内联到 HTML 中（约 200KB），或提供 `--offline` 选项。
**工作量：** 0.5 天

#### P2-4: Store 的 JSON 写入非原子操作

**文件：** `src/mcp_recruiter/core/store.py` 第 85-87 行
**问题：** `write_text()` 直接写入目标文件，如果进程在写入中途崩溃，文件会损坏。
**改法：** 先写入临时文件，再 `os.replace()` 原子替换。
**工作量：** 0.5 天

#### P2-5: WebSearchSource HTML 解析脆弱

**文件：** `src/mcp_recruiter/registry/web_search_source.py` 第 128-164 行
**问题：** 使用正则表达式解析 DuckDuckGo HTML 搜索结果，class 名变更即失效。
**改法：** 使用 `selectolax` 或 `beautifulsoup4` 做 DOM 解析，更健壮。或改用 DuckDuckGo 的官方 API。
**工作量：** 1 天

#### P2-6: `_load_job` 无 YAML schema 校验

**文件：** `src/mcp_recruiter/cli/pipeline.py` 第 48-64 行
**问题：** 直接从 dict 构造 Pydantic 模型，如果 YAML 字段类型不匹配（如 `min_stars: "abc"`），报错信息不友好。
**改法：** 使用 Pydantic 的 `TypeAdapter` 或 `model_validate` 做完整校验，给出友好的错误提示和行号。
**工作量：** 0.5 天

#### P2-7: `interactive_create_job` 返回类型不一致

**文件：** `src/mcp_recruiter/cli/interactive.py` 第 135-149 行
**问题：** 函数签名返回 `str`，但 `_smart_create_job` 和 `_manual_create_job` 返回 `tuple[str, dict]`。取消时返回 `""` 或 `("", {})`，调用方需要处理两种空值。
**改法：** 统一返回 `tuple[str, dict]`，空路径用 `""` 表示取消。
**工作量：** 0.5 天

---

### P3 — 体验优化

#### P3-1: TUI 不支持返回上一步

**问题：** 交互式创建 JD 时，填错第 6 步无法回到第 5 步修改，只能取消重来。
**改法：** 每步确认前增加 "返回上一步" 选项。
**工作量：** 1 天

#### P3-2: 搜索关键词默认中文

**问题：** TUI 默认搜索关键词为 `"mcp server"`（英文），但 `job_description.yaml` 示例中 `required_capabilities` 使用中文（如 `"文件读取"`）。GitHub 搜索中文关键词效果差。
**改法：** 在 TUI 中提示用户输入英文关键词；或用 LLM 将中文能力自动翻译为英文搜索词。
**工作量：** 0.5 天

#### P3-3: 搜索进度反馈不足

**问题：** 多源搜索时只显示 "Generated N search query variants"，不显示每个源的搜索进度和结果数。
**改法：** 使用 Rich 的 `Progress` 组件，显示每个源的实时状态（搜索中 / 完成 / 失败 / 结果数）。
**工作量：** 1 天

#### P3-4: 报告无 PDF 导出

**问题：** 只支持终端和 HTML 输出，不支持 PDF。分享报告时需要打开 HTML 文件。
**改法：** 使用 `weasyprint` 或 `pdfkit` 将 HTML 转为 PDF。
**工作量：** 1 天

#### P3-5: 无 `--dry-run` 模式

**问题：** 无法在不实际执行搜索的情况下预览 JD 解析结果和搜索策略。
**改法：** 增加 `--dry-run` 选项，只打印解析后的 JD 和搜索计划，不执行搜索。
**工作量：** 0.5 天

---

## 三、功能补充建议

### 3.1 候选源扩展

| 功能 | 价值 | 实现思路 | 工作量 |
|------|------|---------|--------|
| **Docker Hub 源** | MCP 工具越来越多以 Docker 镜像分发，搜索 Docker Hub 可以发现更多候选 | 新增 `DockerHubSource`，调用 Docker Hub API 搜索 `mcp` 关键词 | 2 天 |
| **GitHub Code Search 深度集成** | 当前 `search_code` 方法已实现但未被 aggregator 调用 | 在 `search_all_strategies` 中启用 code search，发现没有 topic 标签但有 MCP SDK import 的项目 | 1 天 |
| **自定义源插件** | 允许用户添加企业内部源（如私有 npm registry、私有 GitHub org） | 通过 entry_points 注册自定义 `RegistrySource`，配置文件中指定启用 | 3 天 |

### 3.2 评分与评估维度

| 功能 | 价值 | 实现思路 | 工作量 |
|------|------|---------|--------|
| **安全审计维度** | 评估候选工具的安全风险（权限范围、网络访问、文件系统访问） | 分析 MCP 工具的 `tools_provided` 的 parameters schema，识别敏感操作（文件写入、网络请求、命令执行） | 3 天 |
| **兼容性评分** | 评估候选工具与用户环境的兼容性（Python 版本、Node 版本、OS 支持） | 从 raw_metadata 提取 `engines` / `requires-python` / classifiers 字段，与用户环境对比 | 2 天 |
| **LLM 辅助评估** | 用 LLM 阅读 README 并生成定性评估（优缺点、适用场景、注意事项） | 在终面阶段调用 LLM，传入 README 摘要和 ScoreCard，生成自然语言评估 | 2 天 |
| **对比模式** | 支持同时运行多个 JD 对同一批候选的评分，对比不同需求下的表现 | 新增 `compare` 命令，接受多个 JD 文件，输出交叉对比矩阵 | 3 天 |

### 3.3 缓存与增量

| 功能 | 价值 | 实现思路 | 工作量 |
|------|------|---------|--------|
| **增量搜索** | 重复运行同一 JD 时，只搜索新增/变更的候选 | 基于 candidate identifier + last_updated 做增量判断 | 2 天 |
| **候选数据库** | 将 JSON 文件存储升级为 SQLite，支持查询和历史对比 | 使用 `sqlite-utils`（已在 optional deps 中），实现 `PipelineStore` 的 SQLite 后端 | 3 天 |
| **搜索结果版本化** | 保留每次搜索的完整结果，支持历史对比 | 在 store 中增加 `search_runs` 表，记录每次运行的 candidate snapshot | 2 天 |

### 3.4 并发与性能

| 功能 | 价值 | 实现思路 | 工作量 |
|------|------|---------|--------|
| **并发沙盒测试** | 当前候选者串行测试，N 个候选 × M 个场景耗时很长 | 使用 `asyncio` + `subprocess` 并发执行沙盒测试，限制并发数 | 2 天 |
| **搜索并发控制** | 多源搜索已用 `asyncio.gather`，但缺少并发限制和超时 | 添加 `asyncio.Semaphore` 控制每源并发，添加全局超时 | 1 天 |
| **流式输出** | 搜索过程中实时显示发现的候选，而不是等全部完成 | 使用 `asyncio.Queue` + Rich Live 实时渲染 | 1.5 天 |

### 3.5 可观测性

| 功能 | 价值 | 实现思路 | 工作量 |
|------|------|---------|--------|
| **运行摘要持久化** | 每次运行生成可追溯的摘要（JD ID、搜索词、候选数、耗时、报告路径） | 在 store 中保存 `PipelineRun` 记录 | 1 天 |
| **结构化日志** | 见 P1-5 | — | 1 天 |
| **性能指标** | 记录每个阶段的耗时、每个源的响应时间、LLM token 消耗 | 在 pipeline 中埋点，输出到日志或报告 | 2 天 |

### 3.6 报告交互化

| 功能 | 价值 | 实现思路 | 工作量 |
|------|------|---------|--------|
| **HTML 报告增加交互** | 支持排序、筛选、搜索候选；点击展开详情 | 在 HTML 模板中增加 Vanilla JS 交互逻辑 | 2 天 |
| **候选详情页** | 每个候选人在报告中可展开查看详细指标、测试日志、README 摘要 | 在 HTML 中增加折叠面板 | 1.5 天 |
| **导出为 Markdown** | 方便粘贴到 Confluence / Notion / GitHub Issue | 新增 `render_markdown()` 函数 | 1 天 |

### 3.7 配置化与插件化

| 功能 | 价值 | 实现思路 | 工作量 |
|------|------|---------|--------|
| **评分因子插件** | 用户自定义评分因子（如 "是否支持 SSE 传输" 加分） | 通过 entry_points 注册自定义 factor，在配置文件中引用 | 3 天 |
| **搜索策略配置** | 允许在配置文件中定义搜索策略（哪些源启用、每个源的查询模板） | 在 `AppConfig` 中增加 `search_strategies` 字段 | 2 天 |
| **多语言支持** | 报告/TUI 支持中英文切换 | 抽取所有用户可见字符串到 i18n 字典 | 3 天 |

---

## 四、工程质量

### 4.1 测试策略

**单元测试（优先级最高）：**
- `tests/test_models.py` — 模型构造、序列化、默认值
- `tests/test_hard_filter.py` — 各过滤条件的通过/不通过
- `tests/test_soft_scorer.py` — 评分函数的边界值（0 stars、空 capabilities、极大值）
- `tests/test_scoring_engine.py` — 综合评分计算、排名、strengths/weaknesses 生成
- `tests/test_normalizers.py` — log_normalize / min_max_normalize 的边界
- `tests/test_cache.py` — TTL 过期、key 生成
- `tests/test_resume_builder.py` — 各 source 的简历构建
- `tests/test_config.py` — 配置加载、默认值、环境变量

**集成测试：**
- `tests/test_pipeline_dry_run.py` — 使用 mock 数据跑完整 pipeline（跳过沙盒）
- `tests/test_registry_integration.py` — 真实 API 调用（标记为 slow，CI 中可选启用）

**沙盒测试：**
- `tests/test_sandbox_manager.py` — 使用安全的 mock 命令测试沙盒流程

**工具链：**
- pytest + pytest-asyncio + pytest-cov
- 在 `pyproject.toml` 中增加 `[tool.pytest.ini_options]` 配置

### 4.2 CI

```yaml
# .github/workflows/ci.yml
name: CI
on: [push, pull_request]
jobs:
  test:
    runs-on: ubuntu-latest
    strategy:
      matrix:
        python-version: ["3.11", "3.12"]
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: ${{ matrix.python-version }}
      - run: pip install -e ".[all]" pytest pytest-asyncio pytest-cov ruff mypy
      - run: ruff check src/
      - run: mypy src/ --ignore-missing-imports
      - run: pytest --cov=mcp_recruiter --cov-report=term-missing
```

### 4.3 类型检查

- 当前 mypy 配置在 `pyproject.toml` 中已有，但 `strict: false`
- 逐步提升：先确保 `--ignore-missing-imports` 通过，再逐步开启 strict

### 4.4 错误处理

**当前问题：**
- 大量 `except Exception: pass` 或 `except Exception as e: print(...)`
- 网络请求失败静默忽略，用户不知道哪些源失败了

**改进：**
- 定义领域异常：`RegistryError`, `SandboxError`, `ScoringError`
- 在 pipeline 层捕获并汇总所有错误，在报告中展示 "搜索异常摘要"
- 对用户可见的错误提供修复建议（如 "GITHUB_TOKEN 未设置，搜索可能不完整"）

### 4.5 安全

| 项目 | 当前状态 | 改进 |
|------|---------|------|
| 沙盒隔离 | 使用 `subprocess` + `shell=True`，无真正隔离 | 实现 Docker 隔离（已有 docker optional dep）；限制 CPU/内存/网络/文件系统 |
| 密钥管理 | 环境变量或配置文件明文存储 | 支持 macOS Keychain / systemd-creds / `.env` 文件（加入 .gitignore） |
| 命令注入 | `_build_test_command` 字符串拼接 | 见 P1-2 |
| 依赖安全 | 无依赖审计 | 在 CI 中增加 `pip-audit` |

### 4.6 性能

| 瓶颈 | 当前 | 改进 |
|------|------|------|
| 多源搜索 | 已并发（asyncio.gather） | 增加超时和重试 |
| Awesome 列表 GitHub 补充 | 串行 | 并发（见 P2-2） |
| 沙盒测试 | 串行 | 并发（见 3.4） |
| LLM 调用 | 单次，无缓存 | 增加缓存（相同输入复用结果） |

---

## 五、分阶段路线图

### Phase 1 — 快速见效（1-2 周）

> 目标：修复阻塞性 bug，补齐测试，让现有功能真正跑通。

| # | 任务 | 优先级 | 依赖 | 验收标准 | 预估 |
|---|------|--------|------|---------|------|
| 1.1 | 修复 P0-1: manager.py 的 import json | P0 | 无 | `python -c "from mcp_recruiter.sandbox.manager import SandboxManager"` 不报错 | 5 min |
| 1.2 | 修复 P0-2: aggregator._ttl_for_source 补全映射 | P0 | 无 | 所有 RegistrySource 枚举值都能返回 TTL | 5 min |
| 1.3 | 修复 P0-3: 合并 asyncio.run() 调用 | P0 | 无 | pipeline 在各种 Python 环境下正常运行 | 30 min |
| 1.4 | 修复 P0-4: 初试评分使用 JD 配置的权重 | P0 | 无 | 不同 preset 产出不同排名 | 30 min |
| 1.5 | 创建 tests/ 目录，编写核心单测 | P1 | 1.1-1.4 | pytest 通过，覆盖 models/filter/scorer/engine/normalizers | 2 天 |
| 1.6 | 引入 logging 替换 print | P1 | 无 | 无 print 语句，`--verbose` 可控制日志级别 | 1 天 |
| 1.7 | 配置读取环境变量 | P1 | 无 | GITHUB_TOKEN / OPENAI_API_KEY 从环境变量生效 | 0.5 天 |
| 1.8 | 添加 .github/workflows/ci.yml | P1 | 1.5 | CI 在 push 时自动运行 ruff + pytest | 0.5 天 |

**Phase 1 交付物：** 可正常运行的完整 pipeline + 基础测试套件 + CI

### Phase 2 — 结构优化（2-4 周）

> 目标：提升代码质量、安全性和可扩展性。

| # | 任务 | 优先级 | 依赖 | 验收标准 | 预估 |
|---|------|--------|------|---------|------|
| 2.1 | 统一评分逻辑（P1-3） | P1 | Phase 1 | ScoringEngine 为唯一入口，factors.py 被 engine 调用 | 1 天 |
| 2.2 | 接入 ExtensionRegistry（P1-4） | P1 | Phase 1 | 新增 CandidateType 无需修改核心代码 | 1.5 天 |
| 2.3 | 修复沙盒命令注入（P1-2） | P1 | Phase 1 | 测试脚本通过文件传递参数，不使用 shell=True | 1 天 |
| 2.4 | YAML schema 校验（P2-6） | P2 | Phase 1 | 错误 YAML 给出友好提示 | 0.5 天 |
| 2.5 | LLM 客户端重试（P2-1） | P2 | Phase 1 | 429/500 自动重试 3 次 | 0.5 天 |
| 2.6 | Awesome 列表并发补全（P2-2） | P2 | Phase 1 | 30 个候选的 GitHub 补全耗时 < 10 秒 | 0.5 天 |
| 2.7 | HTML 报告离线化（P2-3） | P2 | Phase 1 | 断网环境下 HTML 报告图表正常渲染 | 0.5 天 |
| 2.8 | Store 原子写入（P2-4） | P2 | Phase 1 | 写入中途 kill 不损坏文件 | 0.5 天 |
| 2.9 | 搜索进度实时显示（P3-3） | P3 | Phase 1 | Rich Progress 显示每源状态 | 1 天 |
| 2.10 | TUI 返回上一步（P3-1） | P3 | Phase 1 | 每步可选择返回 | 1 天 |
| 2.11 | 增加 `--dry-run` 模式（P3-5） | P3 | Phase 1 | 只打印 JD 解析结果和搜索计划 | 0.5 天 |
| 2.12 | 集成测试 | P1 | 2.1-2.3 | mock 数据跑完整 pipeline 通过 | 1 天 |

**Phase 2 交付物：** 结构更清晰的代码 + 安全加固 + 更好的用户体验

### Phase 3 — 长期演进（1-3 月）

> 目标：功能扩展，提升项目价值和可推广性。

| # | 任务 | 优先级 | 依赖 | 验收标准 | 预估 |
|---|------|--------|------|---------|------|
| 3.1 | Docker Hub 源 | P2 | Phase 2 | 搜索 Docker Hub 发现 MCP 镜像 | 2 天 |
| 3.2 | 安全审计维度 | P2 | Phase 2 | 评分中包含安全风险分析 | 3 天 |
| 3.3 | 候选数据库（SQLite） | P2 | Phase 2 | 支持历史查询和增量搜索 | 3 天 |
| 3.4 | 并发沙盒测试 | P2 | 2.3 | N 个候选并发测试，总耗时接近单候选耗时 | 2 天 |
| 3.5 | HTML 报告交互化 | P3 | Phase 2 | 支持排序/筛选/展开详情 | 2 天 |
| 3.6 | LLM 辅助评估 | P3 | Phase 2 | 报告中包含 LLM 生成的定性分析 | 2 天 |
| 3.7 | 评分因子插件 | P3 | 2.1 | 通过 entry_points 注册自定义因子 | 3 天 |
| 3.8 | PDF 导出 | P3 | Phase 2 | `--format pdf` 输出 PDF 报告 | 1 天 |
| 3.9 | Markdown 导出 | P3 | Phase 2 | `--format md` 输出 Markdown 报告 | 1 天 |
| 3.10 | 对比模式 | P3 | 3.3 | 多 JD 交叉对比 | 3 天 |
| 3.11 | 兼容性评分 | P3 | Phase 2 | 评估候选与用户环境的兼容性 | 2 天 |
| 3.12 | 运行摘要持久化 | P3 | 3.3 | 每次运行可追溯 | 1 天 |

**Phase 3 交付物：** 功能丰富的技术方案评估平台，具备推广价值

---

## 六、总结

### 当前项目成熟度

| 维度 | 评分 | 说明 |
|------|------|------|
| 架构设计 | ★★★★☆ | 分层清晰，模块划分合理，招聘隐喻贯穿一致 |
| 功能完整度 | ★★★☆☆ | 核心流程已实现但有多处运行时 bug |
| 代码质量 | ★★☆☆☆ | 无测试、无 CI、评分逻辑分散、print 调试 |
| 安全性 | ★★☆☆☆ | 沙盒无真正隔离、命令注入风险 |
| 可扩展性 | ★★★☆☆ | 扩展接口已定义但未接入，插件机制待完善 |
| 用户体验 | ★★★☆☆ | TUI 交互友好，但缺少回退/预览/进度等细节 |

### 最关键的 5 件事

1. **修复 4 个 P0 bug** — 让现有功能真正能跑（半天）
2. **补齐核心单测 + CI** — 防止回归（2 天）
3. **统一评分逻辑** — 消除重复和不一致（1 天）
4. **沙盒安全加固** — 消除命令注入风险（1 天）
5. **结构化日志** — 提升可观测性（1 天）

完成这 5 件事后，项目从 "demo 级" 升级为 "可用级"，后续功能扩展才有意义。
