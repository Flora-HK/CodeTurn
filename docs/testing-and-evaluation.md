# 测试与评测

## 测试分层

| 层级 | 内容 |
|---|---|
| Unit | 状态机、原生 Tool Call、Event、Checkpoint、Context、Policy、Recovery |
| Contract | API、OpenAPI、Provider、Tool Schema、扩展 Port |
| Component | Chat、Project、Tool、审批、取消、预算、压缩和恢复 |
| Integration | PostgreSQL、Git Workspace、Docker、SSE、API、Lease |
| E2E | 桌面/移动浏览器、审批、恢复、压缩、Trace 和可访问性 |
| Evaluation | 确定性修复任务、Mock 与真实模型报告 |
| Retrieval Evaluation | 固定 BM25、Dense、RRF、Rerank 和引用指标 |

## 当前门禁

```powershell
.\scripts\ensure-databases.ps1 -StartPostgres
.\.venv\Scripts\ruff.exe check src tests
.\.venv\Scripts\ty.exe check src/codeturn
.\.venv\Scripts\pyright.exe --pythonpath .venv\Scripts\python.exe src/codeturn
.\.venv\Scripts\lint-imports.exe
.\.venv\Scripts\python.exe -m pytest tests/unit tests/contract tests/component -q
.\.venv\Scripts\python.exe -m pytest tests/integration -q -m integration
.\.venv\Scripts\alembic.exe check
pnpm --dir web lint
pnpm --dir web test
pnpm --dir web build
pnpm --dir web test:e2e
git diff --check
```

日常开发只运行受影响测试。完整 Integration、E2E 和 Evaluation 在里程碑运行。

## 数据库运行域

| 运行域 | 环境变量 | 默认数据库 |
|---|---|---|
| 开发 | `CODETURN_DEV_DATABASE_URL` | `repairpilot_dev` |
| Integration / Component DB | `CODETURN_TEST_DATABASE_URL` | `repairpilot_test` |
| Web E2E | `CODETURN_E2E_DATABASE_URL` | `repairpilot_e2e` |
| Evaluation | `CODETURN_EVAL_DATABASE_URL` | `repairpilot_eval` |

Test Fixture 只读取 `CODETURN_TEST_DATABASE_URL`，不会回退到应用的
`CODETURN_DATABASE_URL`；每个 profile 的连接名必须与上表一致，否则启动或测试在清理前失败。
E2E 启动前运行 `scripts\ensure-databases.ps1 -StartPostgres`，再只迁移 `repairpilot_e2e`。
`scripts\ensure-databases.ps1` 对已有 Compose 数据卷幂等补齐四个数据库。

2026-12-13 定向门禁实际结果：

```text
评测契约、Grader、报告和数据库隔离 Unit: 15 passed
M1 Harness + Workspace Integration: 8 passed
审批 / Project Tool Component: 10 passed
Web 审批卡片: 2 passed
PostgreSQL profiles: dev / test / e2e / eval created
```

这些是定向结果，不替代完整 Integration 或 E2E 里程碑门禁。

2026-12-13 完整 CI 基线：

```text
Run #26: Success
quality: passed
integration: 50 passed, 7 Windows-entrypoint tests skipped
security: B03-R1 PASS
frontend: 15 Vitest files / 36 tests passed; E2E 21 passed, 3 skipped
```

Windows 本地启动脚本测试在 Linux CI 显式跳过；Windows 本地仍执行并通过。CI E2E 使用
`--workers=1`，对应仓库已确认的稳定单 worker 基线。

## B02 当前门禁结果

2026-12-12 实际运行：

```text
Ruff / ty / Pyright / import-linter: passed
Pyright: 0 errors, 0 warnings, 0 informations
Unit + Contract + Component: 261 passed, 1 skipped in 46.60s
Integration: 49 passed in 334.74s
Web lint: passed
Web unit tests: 35 passed (15 files)
Web build: passed; production chunk-size warning remains non-blocking
Web E2E: 21 passed, 3 skipped with --workers=1
Alembic check: No new upgrade operations detected
git diff --check: passed
```

默认 8-worker E2E 首轮出现两个失败：新建 Session 在 5 秒 URL 断言内仍处于创建状态，
轻/深色 viewport matrix 的 axe 分析超过 30 秒。根因尚未定位；两个失败用例单独以
1 worker 重跑均通过，随后全量 E2E 以 1 worker 得到 `21 passed, 3 skipped`。
因此当前不能表述为 8-worker 门禁稳定通过，也不能在没有进一步诊断时断言具体根因。

手工验证 CodeTurn 时选择 `E:\Projects\codeturn-testbed`，测试命令为
`python -m pytest -q`。该仓库保持确定性、无网络、无外部服务，不与开发快照或 E2E 快照混用。

## Test-First 范围

优先测试：

- Session/Turn 合法与非法状态转换。
- Event sequence、投影和重放。
- Provider 原生 `tools/tool_calls/tool_call_id` Wire Contract。
- 一个模型响应中的多个 Tool Call 和同批审批恢复。
- 同一审批的并发/重复点击只执行一次，旧 approval 不会被重新排队。
- 损坏 Unified Diff 返回 `TOOL_ARGUMENT_INVALID`，不会伪装成路径越界。
- `run_tests` 成功后的连续只读验证会触发收尾 Gate，防止耗尽 Tool Call 预算。
- Project Session 第一个 Turn 完成后可继续第二个 Turn，Workspace 当前 HEAD/generation
  持久更新且不回到来源基线。
- Workspace HEAD 漂移或旧记录迁移失败会明确进入 `WORKSPACE_UNAVAILABLE`，不会永久排队。
- Tool Use/Result 在上下文、压缩和恢复中的配对完整性。
- Checkpoint、租约、取消、幂等和恢复。
- Context Compaction 信息保留和预算。
- 501、1,000 和 5,000 Event 的有界分页与当前 Step 可见性。
- Canonical Intent 去重、Evidence Novelty 和 Progress Gate。
- Tool Result Projection：正文、搜索 preview、测试输出、fallback 和 Duplicate Reuse。
- Tool Schema、Policy、审批和路径边界。
- Workspace 生命周期和重复副作用。
- Goal/Constraint Event Anchor、Summary v3 来源范围和 Tool Group 保护。
- Provider context overflow 的一次 Reactive Rebuild，以及第二次失败终止。
- Memory source Event 验证、临时/secret 拒绝、Namespace 隔离、原子 Admission/Revoke。
- Memory Event 公开投影白名单与 Context/Memory Metrics。

普通 API 映射、Adapter 接线、React 组件和内部重构允许同步补测试。

## Evaluation

```powershell
.\.venv\Scripts\codeturn.exe eval --suite v1
.\.venv\Scripts\codeturn.exe eval-retrieval
```

Manifest-backed Harness：

```powershell
.\.venv\Scripts\codeturn.exe eval-harness `
  --suite-dir evaluation\suites\mechanics `
  --output-root evaluation\reports `
  --case null-guard `
  --baseline b2
```

输出目录包含 `manifest.json`、`results.jsonl`、`summary.md`、`traces/` 和 `failures/`。
`mechanics-m0` 通过兼容 Loader 暴露既有 20 个任务；Case Schema、输入校验、Patch Scope、
Tool Group、Context、Workspace Grader 和五类摘要已建立。

Eval Harness M1 当前为 `PARTIAL`：

- 尚未达到 30 个可执行核心 Case。
- 尚未执行 Fixture 的 baseline / reference / noop / forbidden-path 全套质量门禁。
- Approval、Cancel、进程强杀、Context Overflow 等 Fault Injection 尚未进入 Case Runner。
- Security Suite、Live / Recorded Replay 和每 Run 独立 Eval 数据库或 Schema 尚未接入。

因此不能把当前 20 个 Oracle Replay 任务描述成真实模型 Coding Agent 能力集。

Mock Evaluation 使用确定性动作和真实 Docker Sandbox。真实模型报告必须单独记录：

- Provider 和模型。
- Temperature、Thinking 和 JSON Mode。
- 输入/输出 Token、成本和延迟。
- 任务结果和失败分类。

真实模型不作为普通 CI 前置条件。

## Retrieval Gate

T05 当前门槛：

- B3 Recall@10 `>= 0.80`
- MRR@10 `>= 0.60`
- 引用正确率 `100%`
- 禁止路径泄漏 `0`
- 无结果伪造率 `0`
- 确定性重放 `100%`

评测语料必须排除查询集、设计文档和异构 Web 语料，避免数据泄漏。首次模型加载和缓存命中后
的查询延迟分开记录。

## 尚缺的测试

- 恶意 README、代码注释、Markdown 和角色伪造注入。
- 第二步 Tool 执行失败后的模型恢复。
- Metrics/Trace 的规模、查询次数和口径正确性。
- 真实仓库任务集和模型质量对照。
- 8-worker E2E 的稳定资源预算；当前稳定复现使用 `--workers=1`。
- B03 Memory Prompt Injection、跨 Session 自动 Recall 和多操作员 namespace 对抗。

