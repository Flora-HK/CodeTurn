# V1-03 Mock Agent Loop 阶段报告

> 完成日期：2026-11-27
> 当前分支：`task/root/2026-11-25-repairpilot-bootstrap`
> 最终提交：标签 `v1.03-mock-agent-loop` 指向的提交
> 阶段设计：`docs/superpowers/specs/2026-11-27-v1-03-mock-agent-loop-design.md`

## 1. 阶段结果

V1-03 已建立确定性、事件驱动的单 Run Agent Loop：

```text
Mock Model -> Action -> Mock Tool -> Observation
-> Next Context -> Finish / Approval / Stop
```

本阶段交付：

- 确定性 Scripted Mock Provider。
- 严格 Action JSON 解析。
- 有界、非压缩 ContextBuilder。
- Step、Tool Call、Token、成本、时间和无进展停止策略。
- 连续 Event 序号与测试用内存 EventStore。
- 单 Run Agent Loop 和完整 Event 顺序。
- Mock Tool 与 CompletionValidator 注入边界。
- 非法 Action、模型/工具异常、完成未验证和审批暂停的稳定失败语义。
- Unit、Contract 和 Component 测试门禁。

确认最终标签对应的完整 SHA：

```powershell
git rev-parse v1.03-mock-agent-loop
```

## 2. 主要提交

| Commit | 内容 |
|---|---|
| `7922ad4` | 精简阶段实施计划约束 |
| `9306bd1` | 扩展循环错误码与预算检查助手 |
| `1d6a502` | 严格 Action JSON 解析 |
| `181ba46` | 确定性有界上下文构造 |
| `a338515` | Scripted Mock Provider |
| `3a66952` | 预算与无进展停止策略 |
| `34f5daf` | 有序事件日志写入 |
| `26509cb` | 事件驱动 Mock Agent Loop |

## 3. 修改文件

- `src/repairpilot/domain/errors.py`
- `src/repairpilot/domain/budgets.py`
- `src/repairpilot/runtime/*.py`
- `src/repairpilot/adapters/model/*.py`
- `tests/unit/{domain,runtime,adapters/model}`
- `tests/component/runtime`
- `tests/support`
- `tests/contract/schemas/event.schema.json`
- `pyproject.toml`
- `.github/workflows/ci.yml`
- `README.md`、`docs/engineering/progress.md`、本报告

## 4. 实际验证

每个任务均先增加失败测试并确认失败原因，再做最小实现和局部门禁。

| 命令 | 实际结果 |
|---|---|
| `uv sync --all-groups` | 通过 |
| `uv run ruff format --check .` | 通过 |
| `uv run ruff check .` | 通过 |
| `uv run ty check --python .venv --project . src` | 通过 |
| `uv run pyright` | `0 errors, 0 warnings, 0 informations` |
| `uv run lint-imports` | 5 个契约全部 KEPT |
| `uv run pytest tests/unit tests/contract tests/component -q` | `82 passed` |
| `git diff --check` | 通过 |

关键 Component 场景：

- Tool Observation 进入下一轮请求，完成验证通过后状态为 `COMPLETED`。
- 非法 Action 不执行工具，记录 `ACTION_REJECTED` 后 `RUN_FAILED`。
- 未验证 `FINISH` 不会产生 `COMPLETED`。
- Provider 和 ToolExecutor 异常不会把原始异常文本写入事件。
- 无进展和 Step 预算会按稳定错误码停止。
- `REQUEST_APPROVAL` 返回 `WAITING_APPROVAL`，不执行工具。
- 所有成功/失败场景的事件序号连续。

## 5. 已知局限

- 没有真实 Tool Registry、工具 Schema 或权限策略。
- 没有 Workspace、Sandbox、文件系统或命令执行。
- CompletionValidator 仅为注入式测试边界，不执行真实测试。
- ContextBuilder 只做固定顺序和长度裁剪，不进行 Token 估算、检索或压缩。
- EventStore 只有测试用内存实现；没有数据库、Checkpoint 持久化、租约或恢复。
- 没有 Run API、CLI Run、认证、审批交互或后台任务。

## 6. 与计划偏差

- 按新流程约束，将原计划中“主成功路径”和“控制路径”两个任务合并成一个完整 Loop
  TDD 周期，先同时写成功与控制测试，再统一实现。
- 为支持共享测试工厂，在 pytest 配置中增加仓库根路径。
- 使用 `asyncio.run()` 包装异步测试，没有新增 pytest async 插件。
- 动态事件类通过 `model_validate` 构造，以满足 ty 和 Pyright 对动态字段的类型要求。
- 详细实施计划中的局部代码并未机械照抄，以测试和验收行为为准。

## 7. 源码阅读顺序

1. `src/repairpilot/runtime/action_parser.py`
2. `src/repairpilot/runtime/context_builder.py`
3. `src/repairpilot/runtime/stop_policy.py`
4. `src/repairpilot/runtime/event_journal.py`
5. `src/repairpilot/runtime/tooling.py`
6. `src/repairpilot/runtime/loop.py`
7. `src/repairpilot/adapters/model/mock.py`
8. `tests/component/runtime/test_agent_loop_success.py`
9. `tests/component/runtime/test_agent_loop_control_flow.py`

## 8. 源码理解问题

1. 为什么 ModelResponse 必须先经过 ActionParser 才能进入工具执行？
2. ContextBuilder 如何在字符预算内保留“最近”Observation？
3. StopPolicy 为什么区分模型调用前和 Tool Call 前检查？
4. EventJournal 如何同时保证 Event ID、UTC 时间和序号一致？
5. 为什么合法 `FINISH` 仍然不能绕过 CompletionValidator？

## 9. 手动失败实验

在 `src/repairpilot/runtime/loop.py` 的 `FinishAction` 分支中临时移除
`not validation.passed or not evidence_ok` 检查，使未验证完成也进入 `COMPLETED`。

运行：

```powershell
uv run pytest tests/component/runtime/test_agent_loop_control_flow.py -q
```

预期 `test_unverified_finish_does_not_complete` 失败。恢复检查后重新运行，
预期全部通过。
