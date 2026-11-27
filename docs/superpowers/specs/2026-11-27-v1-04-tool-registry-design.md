# RepairPilot V1-04 Tool Registry 设计

> 状态：Draft，等待用户评审
> 日期：2026-11-27
> 阶段：V1-04 Tool Registry
> 实施基线：`v1.03-mock-agent-loop`

## 1. 目标

V1-04 在 Agent Loop 与工具实现之间建立白名单注册、参数校验和权限预检：

```text
ToolCallAction -> Registry 查找 -> Pydantic 参数校验
-> Policy 决策 -> ALLOW / ASK / DENY -> Handler 或失败 Observation
```

阶段完成后，未注册工具、非法参数和未授权操作都不能进入 Handler。

V1-04 只提供工具契约、Registry、Policy、Dispatcher 和测试 Handler，不实现文件、
Patch、Git、测试进程、Docker 或数据库副作用。

## 2. 上位约束

- `docs/engineering/tools-and-sandbox.md`
- `docs/engineering/agent-protocol.md`
- `docs/engineering/architecture.md`
- `docs/engineering/testing-and-evaluation.md`
- `docs/versions/v1/domain-model.md`
- `docs/superpowers/specs/2026-11-27-v1-03-mock-agent-loop-design.md`

冲突时以上位工程文档为准。

## 3. 范围与非目标

本阶段交付：

- 六个工具的参数模型、结果模型和注册元数据。
- 工具查找、参数校验、规范化参数摘要和权限决策。
- 预检与执行分离的 Tool Registry。
- AgentLoop 集成。
- 未知工具、参数错误和拒绝的结构化失败 Observation。
- 工具 Schema、目录 Schema 和 Event ErrorCode 快照。

不实现：

- 文件系统读写、搜索、Patch、Git Diff 和测试进程。
- Workspace Root、符号链接、路径穿越和命令沙箱。
- Docker、Subprocess Sandbox、资源限制和网络策略。
- 审批界面、审批恢复、持久化、取消和后台任务。
- MCP、插件市场、动态安装或任意 Shell。

## 4. 参考项目取舍

- learn-claude-code：白名单工具、错误回填和权限模式。
- nanobot：Tool Registry、JSON Schema 和 Execution Policy 分层。
- OpenHands：执行边界与控制面分离。
- hello-agents：Action 与 Observation 反馈。
- all-in-rag：结果裁剪和证据边界。

只学习机制，全部代码独立实现。

## 5. 文件结构

```text
src/repairpilot/runtime/tools/
├── __init__.py
├── schemas.py    # 六个参数与结果模型
├── catalog.py    # ToolDefinition 与默认注册目录
├── policy.py     # 权限决策
└── registry.py   # prepare / execute
```

Domain 增加权限模式、风险等级和工具错误码。AgentLoop 从裸 ToolExecutor 迁移为
ToolRegistry。真实 Handler 在 V1-05 实现。

## 6. Domain 扩展

新增枚举：

```text
ToolPermissionMode: READ_ONLY, ASK, AUTO, DENY
ToolRiskLevel: READ, WRITE, PROCESS
```

新增 ErrorCode：

```text
TOOL_NOT_FOUND
TOOL_ARGUMENT_INVALID
TOOL_DENIED
```

Event Schema 快照同步更新，已有错误码值不变。

## 7. 工具 Schema

所有参数和结果模型继承冻结、禁止额外字段的 `DomainModel`。

| 工具 | 参数 | 结果 |
|---|---|---|
| `list_files` | 相对 `path`、`recursive`、`include_hidden`、`max_entries<=2000` | 条目路径、文件/目录、大小、截断 |
| `search_code` | `query`、相对 `path`、`glob`、`case_sensitive`、`max_results<=200` | 路径、行号、受限预览、截断 |
| `read_file` | 相对 `path`、`start_line>=1`、`end_line`，最多 500 行 | 行范围、受限内容、截断 |
| `apply_patch` | 单个 Unified Diff，最大 200,000 字符 | 变更路径、Patch SHA-256、字节数 |
| `run_tests` | 可选测试目标、`timeout_seconds<=600`；命令来自 RunSpec | 参数数组、退出码、耗时、通过/失败数、Artifact、截断 |
| `git_diff` | 相对路径、`context_lines<=10`、`include_untracked` | 受限 Diff、文件数、截断 |

全部结果包含 `summary`、`truncated`、`duration_ms`、`made_progress`。`run_tests`
不接受自由 Shell；`apply_patch` 不能通过参数指定越权写入路径。

## 8. ToolDefinition

冻结注册项：

- `name`
- `description`
- `arguments_model`
- `result_model`
- `permission_mode`
- `risk_level`
- `timeout_seconds`
- `max_output_bytes`
- `requires_artifact`
- `has_side_effects`

默认目录：

| 工具 | 风险 | 默认权限 | 超时秒 | 最大输出字节 | Artifact | 副作用 |
|---|---|---|---:|---:|---|---|
| `list_files` | READ | READ_ONLY | 10 | 131,072 | 否 | 无 |
| `search_code` | READ | READ_ONLY | 10 | 131,072 | 否 | 无 |
| `read_file` | READ | READ_ONLY | 10 | 262,144 | 是 | 无 |
| `apply_patch` | WRITE | ASK | 30 | 65,536 | 是 | 文件 |
| `run_tests` | PROCESS | ASK | 600 | 262,144 | 是 | 进程 |
| `git_diff` | READ | READ_ONLY | 10 | 262,144 | 是 | 无 |

Registry 按 `result.model_dump_json()` 的 UTF-8 字节数执行最大输出限制；超限直接失败，
不能静默返回未声明大小。Artifact 创建属于 V1-05，本阶段只固化 `requires_artifact`。

## 9. Policy

`ToolPolicyConfig` 只包含可信启动配置中的 `auto_enabled_tools`。

顺序：

1. 未注册：`DENY / TOOL_NOT_FOUND`。
2. 参数失败：`DENY / TOOL_ARGUMENT_INVALID`。
3. 注册项 DENY：`DENY / TOOL_DENIED`。
4. READ_ONLY：`ALLOW`。
5. ASK 且在可信 AUTO 集合：`ALLOW`。
6. ASK：`ASK`。
7. AUTO：仅注册项显式声明 AUTO 时允许。

Action 参数和模型文本不能修改 `auto_enabled_tools`。

## 10. Registry

```python
ToolHandler = Callable[[DomainModel, AgentRun], Awaitable[DomainModel]]


class ToolRegistry:
    def prepare(self, action: ToolCallAction, run: AgentRun) -> PreparedToolCall: ...

    async def execute(
        self,
        prepared: PreparedToolCall,
        run: AgentRun,
    ) -> ToolExecutionResult: ...
```

`PreparedToolCall` 包含：

- `tool_name`
- `definition`
- `arguments: DomainModel`
- `decision: PolicyDecision`
- `reason_code`
- `arguments_digest`

约束：

- `prepare()` 永不执行 Handler。
- `execute()` 只接受 `decision=ALLOW`。
- 参数结果和 Handler 返回都按注册模型校验。
- 参数原文不写入日志；摘要使用规范化 JSON SHA-256。

## 11. Handler 与结果

Handler 由可信构造代码注入：

```text
(validated_arguments, run) -> result_model instance
```

Registry 将结果转换为 Observation：

- `summary`
- `structured_data`
- `truncated`
- `duration_ms`
- `made_progress`

Handler 异常、结果模型不匹配或非 ALLOW 执行均产生稳定失败。V1-04 Handler 只存在于
测试或 Mock 构造，不访问宿主 I/O。

## 12. AgentLoop 集成

```text
TOOL_CALL
-> Registry.prepare
-> POLICY_DECIDED
-> ASK: WAITING_APPROVAL + APPROVAL_REQUESTED
-> DENY/错误: OBSERVATION_RECORDED，无 TOOL_STARTED
-> ALLOW: TOOL_STARTED -> Handler -> TOOL_FINISHED/FAILED -> OBSERVATION
```

未知工具、参数错误和拒绝生成失败 Observation，Run 可继续纠正，直到完成、预算耗尽或
无进展停止。ASK 不调用 Handler，不自动批准。

V1-03 的 Mock ToolExecutor 测试迁移为 ToolRegistry + Mock Handler。

## 13. 测试

Unit：

- 六个 Schema 的合法输入、额外字段和边界。
- 目录元数据和默认权限。
- 未知工具、参数错误、READ_ONLY、ASK、AUTO、DENY。
- prepare 不执行 Handler；execute 拒绝非 ALLOW。
- Handler 结果模型校验。

Contract：

- 工具参数、结果和目录 JSON Schema 快照。
- Event ErrorCode 快照同步。

Component：

- 只读工具 ALLOW 后执行并回填 Observation。
- ASK 停在 WAITING_APPROVAL。
- 未知工具、参数错误和 DENY 无副作用且 Loop 可继续。
- AUTO 只对可信显式配置生效。
- Handler 异常和错误结果稳定失败。

## 14. 验收

- 六个工具注册与 Schema 完整。
- 未注册、非法参数和未授权操作都不执行 Handler。
- 默认只读允许，写入/测试 ASK。
- ASK 不自动批准；DENY/错误由 Agent 观察并纠正。
- Registry 与 Loop 事件顺序一致。
- Schema 快照、Unit/Contract/Component、Ruff、ty、Pyright、import-linter 全部通过。
- 不实现真实文件、进程、Git、Docker、数据库或审批恢复。
- 完成后生成阶段报告、更新进度并打 `v1.04-tool-registry` 标签。
