# V1-02 Domain 与协议阶段报告

> 完成日期：2026-11-27
> 当前分支：`task/root/2026-11-25-repairpilot-bootstrap`
> 最终提交：标签 `v1.02-domain-protocols` 指向的提交
> 阶段计划：`docs/superpowers/plans/2026-11-27-v1-02-domain-protocols.md`

## 1. 阶段结果

V1-02 已建立后续 Runtime、Tool Registry、Workspace、Context、Event Store 和
Checkpoint 共用的领域契约与最小 Port。

本阶段交付：

- 冻结、严格校验的 Pydantic 2 Domain 基类。
- 稳定领域枚举与错误码。
- 预算、Run、Action、Event、Workspace、Artifact、Observation、ToolCall 和
  Checkpoint 契约。
- Run 与 Workspace 显式状态转换。
- 覆盖 21 种事件的强类型判别联合。
- `ModelProvider`、`WorkspaceProvider`、`SandboxProvider`、`EventStore`
  四个最小 Protocol。
- Action、Event、Checkpoint JSON Schema 快照。

确认最终标签对应的完整 SHA：

```powershell
git rev-parse v1.02-domain-protocols
```

## 2. 提交历史

| Commit | 内容 |
|---|---|
| `9f3090e` | 严格领域基类、枚举和稳定错误 |
| `baeed97` | 预算上限与单调消耗 |
| `31c68d4` | 模型、Workspace、Artifact 与工具结果 DTO |
| `6a1902e` | 强类型 Action 判别联合 |
| `cf95971` | Run 聚合与显式状态机 |
| `82fb7e8` | Event 容器与核心执行事件 |
| `c5a74c5` | 完整工具、审批、上下文和终止事件 |
| `078cf3d` | Checkpoint 与恢复前一致性校验 |
| `23ae109` | 四个最小 Port 与分层依赖门禁 |
| `056b904` | Action、Event、Checkpoint Schema 快照 |

## 3. 修改文件

- `src/repairpilot/domain/*.py`
- `src/repairpilot/ports/*.py`
- `tests/unit/domain/*.py`
- `tests/contract/ports/test_protocol_conformance.py`
- `tests/contract/schema_adapters.py`
- `tests/contract/test_schema_snapshots.py`
- `tests/contract/update_schema_snapshots.py`
- `tests/contract/schemas/*.schema.json`
- `pyproject.toml`
- `docs/superpowers/specs/2026-11-27-v1-02-domain-protocols-design.md`
- `docs/superpowers/plans/2026-11-27-v1-02-domain-protocols.md`
- `README.md`、`docs/engineering/progress.md`、本报告

## 4. 实际验证

每个任务均先增加测试、运行并确认缺失实现或行为失败，再写最小实现并运行局部门禁。

| 命令 | 实际结果 |
|---|---|
| `uv sync --all-groups` | 成功，解析 74 个包，检查 72 个包 |
| `uv run ruff format --check .` | 通过 |
| `uv run ruff check .` | 通过 |
| `uv run ty check --python .venv --project . src` | 通过 |
| `uv run pyright` | `0 errors, 0 warnings, 0 informations` |
| `uv run lint-imports` | 5 个契约全部 KEPT |
| `uv run pytest tests/unit tests/contract -q` | `55 passed` |
| `git diff --check` | 通过 |

额外检查：

- Action Schema 包含 `TOOL_CALL`、`REQUEST_APPROVAL`、`FINISH`。
- Event Schema discriminator 包含全部 21 种事件。
- Checkpoint Schema 固定为 `checkpoint-v1`。
- Schema 中不包含 Token、Authorization、完整环境变量或公开存储路径。

## 5. 已知局限

- 只有领域契约，没有 Agent Loop、Action 解析器或停止策略。
- Tool Registry、工具执行、权限策略和审批流程尚未实现。
- Workspace/Sandbox/Model/EventStore 只有 Protocol，没有 Adapter。
- 没有数据库、Docker、Run API、恢复执行或 Artifact 内容存储。
- Schema 快照是严格回归基线；任何字段变化都必须显式重新生成并评审。
- 当前 WorkspaceRef 不含版本字段，其状态转换不做乐观锁。

## 6. 与计划偏差

- 增加 `tests/__init__.py` 和 `tests/contract/__init__.py`，使 Schema 生成模块可以在
  测试和 `python -m` 下一致导入。
- Schema 快照生成器显式写 LF，避免 Windows 下 CRLF 导致快照反复变脏。
- Run 和 Checkpoint 测试中的 `TestStatus` 使用别名，避免 pytest 将枚举误判为测试类。
- Event 序号测试显式构造 `EmptyPayload`，同时满足 Pyright 严格检查。
- Schema 快照提交与阶段文档提交分开，便于直接识别“契约锁定”和“阶段收口”。

## 7. 源码阅读顺序

1. `src/repairpilot/domain/base.py`
2. `src/repairpilot/domain/enums.py` 与 `errors.py`
3. `src/repairpilot/domain/budgets.py`
4. `src/repairpilot/domain/workspace.py`
5. `src/repairpilot/domain/model.py`、`artifacts.py`、`tooling.py`
6. `src/repairpilot/domain/actions.py`
7. `src/repairpilot/domain/run.py`
8. `src/repairpilot/domain/events.py`
9. `src/repairpilot/domain/checkpoint.py`
10. `src/repairpilot/ports/*.py`
11. `tests/unit/domain`、`tests/contract/ports` 和 `tests/contract/test_schema_snapshots.py`

## 8. 源码理解问题

1. 为什么 Domain 模型需要同时设置 `frozen=True` 和 `extra="forbid"`？
2. 为什么 Event payload 使用判别联合，而不是允许任意 JSON 字典？
3. 为什么 `no_progress_streak` 放在 `AgentRun`，而 Token、成本和时间放在
   `BudgetUsage`？
4. `transition_run()` 如何同时防止非法状态跳转和旧版本覆盖新状态？
5. 四个 Port 为什么只依赖 Domain 类型，而不能依赖 Adapter 或上层模块？

## 9. 手动失败实验

在 `src/repairpilot/domain/base.py` 临时增加：

```python
import fastapi
```

运行：

```powershell
uv run lint-imports
```

预期 `Domain cannot depend on infrastructure` 契约失败。删除该导入后重新运行，
预期 5 个契约全部 KEPT。还可修改 `tests/contract/schemas/action.schema.json`
中的任意字段并运行 `uv run pytest tests/contract/test_schema_snapshots.py -q`，
确认 Schema 变化会使快照测试失败。
