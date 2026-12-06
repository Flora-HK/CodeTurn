# CodeTurn 当前进度

> 最后更新：2026-12-06
> 当前分支：`task/codex/2026-12-05-t05-repository-rag`
> T03 起点 commit：`8c19feb`；T03 结果 commit：`da84e66`
> 当前状态：T05 Repository RAG 已通过完整质量和里程碑门禁

## T01 基线复现

- 新增 `scripts/reproduce.ps1`，支持 `Check`、`Dependencies`、`Smoke` 和 `Baseline`。
- 一键准备 Python/Web 依赖、PostgreSQL、Sandbox 镜像和数据库迁移。
- 新增一条完整 API → Session → Turn → Tool Loop → Event/SSE 集成测试。
- 建立 `docs/evidence/`，固化 commit、环境、命令、通过数和已知阻塞。
- README 与进度文档已修正为：一个 Turn 支持多 Step Model–Tool Loop。

## T02 LLM 调用可靠性

- HTTP 429、5xx、超时、连接错误和非法模型响应使用有界指数退避。
- 认证、普通 4xx 和未知异常立即失败；重试与 Fallback 不重放 Tool。
- 重试耗尽后可使用确定性 Fallback，或配置为返回稳定 `MODEL_ERROR`。
- 记录请求/尝试/失败分类、重试、Fallback、Token、成本和 P50/P95 延迟快照。
- 已完成 9 类失败注入和 Turn 内重试纵向回归。

## T03 Metrics + Tracing

- 请求级 `X-Trace-ID` 贯穿 API、Session、Turn、Model、Tool 和持久 Event。
- Event REST 投影新增 `trace_id`，兼容复用既有 `correlation_id` 存储。
- 新增 `/observability/metrics` 和 `/observability/traces/{trace_id}`。
- 指标覆盖 HTTP、Turn、Model、Tool、Approval 和 Context。
- 新增响应式“运行观测”工作台页面，支持指标刷新与 Trace ID 查询。
- 故障注入验证可从失败指标定位到同一 trace 的 `TURN_FAILED` Event。

## T04 Step 证据、预算与恢复

- Model、Decision、Policy、Approval、Tool 和 Observation 从 Step 开始共享稳定 `step_id`。
- 模型原始响应持久化为 `MODEL_OUTPUT` Artifact；Event 只保存引用和哈希，恢复时校验后重放。
- 新增 Event 派生的 `ExecutionPlanProjection` 和 Turn Plan API；相同 Event 可稳定重放。
- 执行 Step、Tool、费用、活跃墙钟和无进展预算；预算失败携带稳定 `budget_kind`。
- 相同 Tool、参数、Workspace generation 和 Observation 证据达到限制时以 `NO_PROGRESS` 停止。
- 取消与墙钟可打断模型重试和 Tool 等待；写入后读取和参数变化不会仅因名称重复被误杀。
- Running Turn 从持久 Event/Checkpoint 恢复，模型请求中断时复用原 Step，Tool 中断不自动重放。
- 新增 `TURN_RESUMED`、Checkpoint 一致性和 Workspace 校验；恢复竞争由租约限制为单所有者。
- 公开 Event 与 Plan 投影移除模型正文、完整 Tool 输出和完整 Decision 参数。

## T05 Repository RAG

- 建立安全 Workspace 扫描、Repository Map、AST/Tree-sitter/Markdown 结构切分和版本化派生缓存。
- 实现代码分词、BM25F、双 Dense、加权 RRF、BGE Rerank、文件/行级引用和无结果门限。
- 新增 `search_repository`，复用 Tool Schema、Policy、Path Guard、预算、取消、Artifact 和 Context。
- 增加 Repository Index/Search Event、Metrics、Trace、公开投影和 Turn Evidence 搜索面板。
- 固定 60 条查询覆盖中文、英文、精确符号和无结果，并排除查询集/文档数据泄漏。
- B3 实测 Recall@10 `0.836364`、MRR@10 `0.643074`、引用 `100%`、无结果伪造 `0`、
  确定性重放 `100%`。

## 已实现

- Session、Turn、Message、Event、Checkpoint、Artifact 持久模型。
- CHAT 与 PROJECT Session。
- Session 级 Event sequence、REST、SSE、断线续传。
- 单活动 Turn、FIFO 队列、Turn 租约和启动恢复。
- 持久隔离 Git Workspace 与跨 Turn attach。
- 只读分析、Patch、Docker Pytest、Diff、Tool Trace。
- 持久审批、拒绝、取消和批准后单次执行。
- Session 摘要与 Turn 证据双层压缩。
- Session 工作台、审批卡、Budget、Artifact、Changes、Tests、Trace、Compaction。
- MCP、Skill、Repository Search Port 契约。
- 20 个现有 Python 修复任务迁移到新 Session/Turn 评测链。

## 架构事实

- `domain` 不依赖 FastAPI、数据库、Docker、httpx 或模型 SDK。
- `runtime` 只依赖 Domain 和 Ports。
- Event 是执行事实源；Message、Turn、Tool Trace 是投影。
- 模型和 Sandbox 调用期间不持有数据库写事务。
- 来源仓库不修改；Workspace 使用隔离 Git Snapshot。
- `TurnRunner` 在 `max_steps` 和预算内循环多个 Model–Tool Step。

## 当前限制

- 单操作员和本机部署。
- MCP 和 Skill 管理只有 Port 契约；Repository RAG 已实现本地 SQLite/FastEmbed 链路。
- 真实模型评测需单独配置和显式运行，不进入普通 CI。
- Windows 当前用户无法创建符号链接，相关安全测试在支持符号链接的环境执行。
- HTTP 请求指标当前保存在进程内；业务指标从 Event 重建，尚未接入 Prometheus/OpenTelemetry。

## 当前验证

- 当前证据：[T01 baseline](evidence/codeturn-t01-baseline_2026-12-03.md)。
- 当前证据：[T02 model reliability](evidence/codeturn-t02-model-reliability_2026-12-03.md)。
- 当前证据：[T03 observability](evidence/codeturn-t03-observability_2026-12-05.md)。
- 当前证据：[T04 step evidence](evidence/codeturn-t04-step-evidence_2026-12-05.md)。
- 当前证据：[T05 Repository RAG](evidence/t05-repository-rag.md)。
- Unit + Contract + Component：`156 passed, 1 skipped`。
- PostgreSQL + Docker + API + Workspace Integration：`23 passed`。
- Web Vitest：`33 passed`。
- Playwright 桌面 + 移动：`21 passed, 3 skipped`。
- v1 Evaluation：`60/60`；Retrieval B0–B3：门禁通过。
- Ruff、ty、Pyright、import-linter、Alembic check、前端 lint/test/build：通过。
