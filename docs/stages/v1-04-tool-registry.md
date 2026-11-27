# V1-04 Tool Registry 阶段报告

> 完成日期：2026-11-27
> 当前分支：`task/root/2026-11-25-repairpilot-bootstrap`
> 最终提交：标签 `v1.04-tool-registry` 指向的提交
> 阶段设计：`docs/superpowers/specs/2026-11-27-v1-04-tool-registry-design.md`

## 1. 阶段结果

V1-04 已建立白名单 Tool Registry：

```text
ToolCallAction -> Schema validation -> trusted policy
-> ALLOW / ASK / DENY -> Handler or recoverable Observation
```

交付内容：

- 六个工具参数与结果 Schema。
- 六个工具的风险、默认权限、超时、输出和副作用元数据。
- 未知工具、非法参数和拒绝的稳定错误码。
- 预检与执行分离的 Tool Registry。
- 默认只读允许、写入/测试 ASK、可信 AUTO。
- AgentLoop 对 ALLOW、ASK、DENY、未知和非法工具调用的处理。
- 工具 Schema、目录和 Event ErrorCode 快照。

确认完整 SHA：

```powershell
git rev-parse v1.04-tool-registry
```

## 2. 主要提交

| Commit | 内容 |
|---|---|
| `29194fe` | 工具权限与错误契约 |
| `454856b` | 六工具参数与结果 Schema |
| `71fb98c` | 工具目录与权限决策 |
| `e1fd702` | Registry 预检与执行 |
| `0d1c65a` | AgentLoop Registry 集成 |
| `91f0563` | 工具协议与权限矩阵 |

## 3. 修改文件

- `src/repairpilot/domain/{enums,errors}.py`
- `src/repairpilot/runtime/tools/*.py`
- `src/repairpilot/runtime/{loop,tooling}.py`
- `tests/unit/runtime/tools/*`
- `tests/contract/{tool_snapshot.py,update_tool_snapshots.py,test_tool_schema_snapshots.py}`
- `tests/contract/schemas/{tool.schema.json,tool_catalog.schema.json,event.schema.json}`
- `tests/component/runtime/*`
- `README.md`、`docs/engineering/progress.md`、本报告

## 4. 实际验证

每个任务均先写失败测试，再实现和运行局部门禁。

| 命令 | 实际结果 |
|---|---|
| `uv sync --all-groups` | 通过 |
| `uv run ruff format --check .` | 通过 |
| `uv run ruff check .` | 通过 |
| `uv run ty check --python .venv --project . src` | 通过 |
| `uv run pyright` | `0 errors, 0 warnings, 0 informations` |
| `uv run lint-imports` | 5 个契约全部 KEPT |
| `uv run pytest tests/unit tests/contract tests/component -q` | `103 passed` |
| `git diff --check` | 通过 |

关键场景：

- READ_ONLY Handler 接收验证后的参数并回填 Observation。
- apply_patch/run_tests 默认 ASK，ASK 不执行 Handler。
- 可信 AUTO 只对显式启用的工具生效。
- 未知工具、非法参数和 DENY 不产生 TOOL_STARTED，Loop 可继续纠正。
- Handler 异常和无效结果映射为 `TOOL_EXECUTION_FAILED`。
- Event 序号和 ToolCall ID 在 Policy/Tool 事件间保持一致。

## 5. 已知局限

- 没有真实文件、搜索、Patch、Git 或测试进程 Handler。
- Workspace Root、路径穿越、符号链接和命令沙箱属于 V1-05。
- Artifact 只保留元数据字段，没有实际存储实现。
- 审批只停留在 WAITING_APPROVAL，没有批准、拒绝或恢复流程。
- 没有 MCP、动态工具、远程执行或任意 Shell。

## 6. 与计划偏差

- 按精简流程将 Loop 主路径和控制路径合并为一次完整 Registry 集成 TDD 周期。
- 为符合冻结 Schema，旧 Component 测试中的 `read_file` 调用补充了 `end_line`。
- Tool Registry 使用注入 Handler，未新增顶层 Port 或 Adapter 层接口。

## 7. 源码阅读顺序

1. `src/repairpilot/runtime/tools/schemas.py`
2. `src/repairpilot/runtime/tools/catalog.py`
3. `src/repairpilot/runtime/tools/policy.py`
4. `src/repairpilot/runtime/tools/registry.py`
5. `src/repairpilot/runtime/loop.py` 的 ToolCall 分支
6. `tests/unit/runtime/tools`
7. `tests/component/runtime/test_tool_registry_integration.py`
8. `tests/contract/test_tool_schema_snapshots.py`

## 8. 源码理解问题

1. 为什么 `prepare()` 必须在任何 Handler 副作用前完成？
2. 为什么 `ASK` 不能在 Registry 内自动转换成执行？
3. 未知工具、非法参数和 DENY 为什么返回 Observation 而不是抛穿 Loop？
4. 可信 AUTO 与模型参数提升权限的边界在哪里？
5. Handler 结果为什么要再次按注册结果模型和输出上限校验？

## 9. 手动失败实验

在 `ToolRegistry.execute()` 临时移除 `decision is ALLOW` 检查，运行：

```powershell
uv run pytest tests/unit/runtime/tools/test_tool_registry.py -q
```

预期 `execute()` 的 ASK 拒绝测试失败。恢复检查后重新运行，预期通过。
