# Agent Protocol 约束

> 状态：v0
> 目的：限制 Agent Loop、动作、事件、上下文和恢复语义
> Schema 版本：`agent-protocol-v1`

## 1. Run 状态

```text
CREATED
RUNNING
WAITING_APPROVAL
COMPLETED
FAILED
CANCELLED
```

合法转换：

```text
CREATED -> RUNNING
CREATED -> FAILED
CREATED -> CANCELLED
RUNNING -> WAITING_APPROVAL
RUNNING -> COMPLETED
RUNNING -> FAILED
RUNNING -> CANCELLED
WAITING_APPROVAL -> RUNNING
WAITING_APPROVAL -> FAILED
WAITING_APPROVAL -> CANCELLED
```

终态为 `COMPLETED`、`FAILED`、`CANCELLED`。终态不能恢复；恢复需要创建新的 Run，并引用原始 Run ID。

## 2. Action 契约

模型每轮只能产生一个合法 Action。

### 2.1 TOOL_CALL

```json
{
  "type": "TOOL_CALL",
  "tool_name": "read_file",
  "arguments": {
    "path": "src/example.py"
  },
  "reason": "需要读取测试失败的实现文件"
}
```

### 2.2 FINISH

```json
{
  "type": "FINISH",
  "summary": "已修复空值判断并补充回归测试",
  "expected_status": "COMPLETED"
}
```

### 2.3 REQUEST_APPROVAL

```json
{
  "type": "REQUEST_APPROVAL",
  "tool_name": "run_command",
  "arguments": {
    "command": ["pytest", "tests/test_example.py"]
  },
  "reason": "需要在隔离 Workspace 中运行测试"
}
```

`REQUEST_APPROVAL` 只用于策略要求人工确认的操作。

`REQUEST_APPROVAL` 在进入 `WAITING_APPROVAL` 前必须经过 Tool Registry 的注册、
参数 Schema 和权限检查。未知工具或非法参数形成拒绝 Observation，不进入审批等待。

## 3. 工具调用协议

完整调用链：

```text
ACTION_PARSED
-> POLICY_REQUESTED
-> POLICY_DECIDED
-> TOOL_STARTED
-> TOOL_FINISHED 或 TOOL_FAILED
-> OBSERVATION_RECORDED
```

每次工具调用必须包含：

- 唯一 `tool_call_id`
- `tool_name`
- 规范化参数摘要
- 权限决策
- 开始和结束时间
- 结构化结果或稳定错误码
- 是否产生文件或进程副作用

工具原始输出可以存入 Artifact，但回填模型的 Observation 必须脱敏、限长并对齐格式。

## 4. Loop 协议

```text
加载 Run 和检查点
-> 构建有预算的上下文
-> 调用模型
-> 解析并校验 Action
-> 执行策略判断
-> 若需要审批，进入 WAITING_APPROVAL
-> 执行工具并记录 Observation
-> 更新检查点
-> 判断停止条件
-> 下一轮或结束
```

### 4.1 停止条件

至少包含：

- 模型返回合法 `FINISH`，且完成判定通过。
- 达到最大 Step。
- 达到最大 Tool Call。
- 达到 Token 或成本预算。
- 达到墙钟时间预算。
- 连续多次没有新增代码、测试或错误信息。
- 工具或模型出现不可恢复错误。
- 用户取消。

模型声称完成不自动等于任务完成。完成判定至少检查：

- 是否有代码变化。
- 是否执行了约定的测试。
- 测试是否成功，或失败是否能被明确解释。
- 是否存在未解决的工具错误。

## 5. 上下文构造

上下文至少分为：

```text
任务目标和验收标准
当前计划
已完成步骤摘要
最近原始工具结果
已修改文件清单
最后一次测试命令和失败重点
未解决问题
审批与拒绝记录
```

Context Builder 必须：

- 按稳定顺序排列内容。
- 对工具输出执行字段白名单和长度限制。
- 标记内容来源和生成时间。
- 不把完整 Event Log 无条件放入 Prompt。
- 不修改原始 Artifact。

## 6. 上下文压缩

压缩触发条件：

- 上下文超过目标 Token 预算。
- 工具结果累计超过阈值。
- 连续步骤产生重复日志。
- 模型请求前需要释放预算。

压缩必须保留：

- 用户任务和验收标准。
- 当前状态、计划和未完成步骤。
- 修改文件、补丁和关键行号。
- 最后一次测试命令、失败用例和关键断言。
- 已尝试但失败的修复策略。
- 工具调用和结果的对应关系。
- 人工审批和拒绝决定。

压缩输出是新事件，不能覆盖原始事件：

```text
CONTEXT_COMPACTION_STARTED
CONTEXT_COMPACTED
```

压缩后必须运行“恢复信息测试”：使用压缩摘要重新构造上下文，仍能说明下一步和验收目标。

V1-06 实现约定：

- 压缩摘要是确定性结构化 JSON，不调用模型生成。
- Token 估算采用 ASCII 4 字符/Token、非 ASCII 1 字符/Token，并加入 Message 开销。
- `CONTEXT_COMPACTION_STARTED` 在摘要生成前追加，`CONTEXT_COMPACTED` 仅在摘要
  Artifact 写入和上下文重建成功后追加。
- 压缩后仍超输入预算时，在 `MODEL_REQUESTED` 前以 `BUDGET_EXHAUSTED` 停止。

## 7. Checkpoint

检查点至少保存：

- `run_id`
- `checkpoint_version`
- 当前和下一步骤
- 已执行 Step 序号
- 已完成 Tool Call ID
- Workspace 标识和版本
- 已修改文件摘要
- 当前上下文摘要引用
- 最后测试状态
- 等待中的审批

检查点不得保存：

- 进程内锁或线程对象。
- 密钥和完整环境变量。
- 无大小限制的原始日志。
- 无法序列化的依赖对象。

恢复时：

1. 加载最新合法检查点。
2. 验证 Run、Workspace 和 Schema 版本。
3. 检查最后一个 Step 是否完整提交。
4. 跳过已确认完成的工具副作用。
5. 追加 `RUN_RESUMED` 事件。

V1-07 实现约定：

- Event、Run 投影、Checkpoint 和 Artifact 元数据保存在 PostgreSQL。
- Event `(run_id, sequence)` 和 Checkpoint `(run_id, version)` 有唯一约束。
- Run 恢复前获取执行租约，并定期续租；续租失败停止执行。
- 已记录 Observation 的 Tool Call 不重复执行；只有 `TOOL_STARTED` 时不自动重试。
- 恢复从 `RUN_RESUMED(previous_sequence)` 后继续 Event 序号。

V1-08 取消约定：

- 活动 Run 取消只设置协作信号，不直接终止正在进行的模型或工具调用。
- Loop 在调用前和安全点检查信号；命中后保存最后 Checkpoint，再追加唯一的
  `RUN_CANCELLED`。
- 无活动执行的 RUNNING Run 必须先取得执行租约才能取消。
- 终态 Run 再次取消返回当前状态，不产生第二个终态 Event。

V1.5 异步执行约定：

- `POST /agent/runs/start` 在 Run 已持久化并取得租约后返回 `202`。
- 正常执行继续使用原 Agent Loop 和 Event 契约；进程内 Task 不是状态事实源。
- 执行协调器的未处理异常追加 `RUN_FAILED(INTERNAL_ERROR)`。
- `CREATED` 或 `WAITING_APPROVAL` 到 `FAILED` 只用于执行基础设施收口，不能用于绕过
  正常审批或取消语义。
- SSE 使用同一公开 Event 投影，以 `sequence` 续传；终态且事件排空后关闭。

V1.5 审批约定：

- `ApprovalRequest` 与 `APPROVAL_REQUESTED` 保存脱敏、限长的
  `arguments_preview`，不保存或公开完整 Patch 正文作为展示字段。
- `APPROVAL_REQUESTED` 新事件包含 `approval_request_id`；字段可选以兼容旧事件。
- 批准或拒绝先持久化为 `APPROVAL_GRANTED` / `APPROVAL_DENIED`，再通过
  `WAITING_APPROVAL -> RUNNING` 和 `RUN_RESUMED` 继续。
- 批准后使用原 `tool_call_id` 执行一次；拒绝后追加 `DENIED` Observation，不执行工具。
- 已出现 `TOOL_STARTED` 但没有终态 Observation 时，不允许审批自动重试。

## 8. Event 契约

事件字段至少包括：

```text
event_id
run_id
sequence
type
schema_version
created_at
payload
causation_id
correlation_id
```

事件只追加，不覆盖。修复错误状态时追加纠正事件。

Event 名称：

```text
RUN_CREATED
RUN_STARTED
MODEL_REQUESTED
MODEL_RESPONDED
ACTION_PARSED
ACTION_REJECTED
POLICY_DECIDED
APPROVAL_REQUESTED
APPROVAL_GRANTED
APPROVAL_DENIED
TOOL_STARTED
TOOL_FINISHED
TOOL_FAILED
CONTEXT_COMPACTION_STARTED
CONTEXT_COMPACTED
CHECKPOINT_SAVED
RUN_RESUMED
RUN_COMPLETED
RUN_FAILED
RUN_CANCELLED
```

## 9. 错误分类

最低错误类别：

- `MODEL_ERROR`
- `MODEL_TIMEOUT`
- `MODEL_INVALID_OUTPUT`
- `ACTION_INVALID`
- `POLICY_DENIED`
- `TOOL_NOT_FOUND`
- `TOOL_ARGUMENT_INVALID`
- `TOOL_TIMEOUT`
- `TOOL_EXECUTION_FAILED`
- `SANDBOX_UNAVAILABLE`
- `WORKSPACE_ESCAPE`
- `BUDGET_EXHAUSTED`
- `NO_PROGRESS`
- `CHECKPOINT_INVALID`
- `INTERNAL_ERROR`

错误必须由明确类型和稳定错误码表示，禁止依赖自由文本解析控制流。

## 10. 兼容性

- Action、Event 和 Checkpoint 必须带 Schema 版本。
- 新增可选字段保持向后兼容。
- 删除、重命名或改变字段语义必须升级版本并提供迁移方案。
- 恢复旧 Run 前必须验证版本兼容性。
