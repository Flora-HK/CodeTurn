# CodeTurn 测试与评测

## 测试分层

- Unit：状态机、Decision、Event、Checkpoint、Context、Policy。
- Contract：Decision、Session API、OpenAPI、扩展 Port、Context 摘要。
- Component：Chat、Project、Tool、审批、取消、排队、压缩和恢复决策。
- Integration：PostgreSQL、Git Workspace、Docker Sandbox、SSE、API 重启。
- E2E：桌面与移动浏览器中的创建、对话、分析、审批、压缩和证据查看。
- Evaluation：现有 20 个 Python 修复任务的确定性执行。
- Retrieval Evaluation：60+ 固定查询在 CodeTurn Python、TypeScript 和噪声仓库上执行 B0–B3。

## Test-First 范围

优先测试先行：

- Session/Turn 转换。
- Event sequence 与投影。
- Checkpoint、租约、取消和恢复。
- Context 压缩与恢复信息。
- Tool Capability、Schema、审批、路径和命令安全。
- Workspace 生命周期和重复副作用。

API 映射、Adapter、普通工具和 React 组件允许同一纵向切片同步补测试。

## 门禁

切片结束：

```powershell
uv run ruff check src tests
uv run ty check src/codeturn
uv run pyright --pythonpath .venv\Scripts\python.exe src/codeturn
uv run lint-imports
pnpm --dir web lint
pnpm --dir web test
pnpm --dir web build
```

核心边界：

```powershell
uv run pytest tests/integration -q -m integration
pnpm --dir web test:e2e
```

里程碑额外运行：

```powershell
uv run pytest tests/unit tests/contract tests/component -q
uv run alembic check
uv run codeturn eval --suite v1
uv run codeturn eval-retrieval
git diff --check
```

Mock Evaluation 必须确定性并通过真实 Docker Sandbox。真实模型评测单独记录模型、温度、
Token、成本、延迟和失败分类，不作为普通 CI 前置条件。

Repository Retrieval 门禁要求 B3 `Recall@10 >= 0.80`、`MRR@10 >= 0.60`、引用正确率
`100%`、禁止路径泄漏 `0`、无结果伪造率 `0` 和确定性重放 `100%`。评测扫描排除查询集合、
文档与 Web 语料，避免数据泄漏；degraded 结果不能用于通过门禁。首次模型/向量构建时间与
缓存命中后的查询 P50/P95 分开记录。
