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

手工验证 CodeTurn 时选择 `E:\Projects\codeturn-testbed`，测试命令为
`python -m pytest -q`。该仓库保持确定性、无网络、无外部服务，不与开发快照或 E2E 快照混用。

## Test-First 范围

优先测试：

- Session/Turn 合法与非法状态转换。
- Event sequence、投影和重放。
- Provider 原生 `tools/tool_calls/tool_call_id` Wire Contract。
- 一个模型响应中的多个 Tool Call 和同批审批恢复。
- Tool Use/Result 在上下文、压缩和恢复中的配对完整性。
- Checkpoint、租约、取消、幂等和恢复。
- Context Compaction 信息保留和预算。
- 501、1,000 和 5,000 Event 的有界分页与当前 Step 可见性。
- Canonical Intent 去重、Evidence Novelty 和 Progress Gate。
- Tool Result Projection：正文、搜索 preview、测试输出、fallback 和 Duplicate Reuse。
- Tool Schema、Policy、审批和路径边界。
- Workspace 生命周期和重复副作用。

普通 API 映射、Adapter 接线、React 组件和内部重构允许同步补测试。

## Evaluation

```powershell
.\.venv\Scripts\codeturn.exe eval --suite v1
.\.venv\Scripts\codeturn.exe eval-retrieval
```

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

