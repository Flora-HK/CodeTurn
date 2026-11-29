# CodeTurn V1.5 演示手册

## 准备

1. `docker compose up -d postgres`
2. `uv run alembic upgrade head`
3. 启动 API 与 Web。
4. 准备一个可修复的小型 Python Git 仓库，在 `.env` 的允许根目录内。

## 演示一：会话与恢复

1. 创建 CHAT Session。
2. 连续发送两个问题。
3. 刷新页面，确认两个用户消息和两个 Assistant 回复仍在。
4. 展示 Event、Turn 状态和实时连接状态。

## 演示二：仓库分析

1. 创建 PROJECT Session，填写仓库相对路径。
2. 询问仓库结构和关键模块。
3. 展示 Tool Trace、Workspace `READY` 和文件读取证据。
4. 继续追问，确认同一 Workspace 被复用。

## 演示三：Patch、审批与测试

1. 发送修复失败测试的请求。
2. 展示审批卡中的 Tool、原因和脱敏参数预览。
3. 批准 Patch。
4. 在第二个审批节点批准测试。
5. 展示 Changes、PATCH/TEST_LOG Artifact、Exit Code、result commit。
6. 确认来源仓库未变。

## 演示四：取消与恢复

1. 在等待审批时停止 Turn，确认状态变为已停止。
2. 或重启 API 后批准此前等待的 Turn。
3. 浏览器从最后 Event sequence 重连，不重复 Patch。

## 演示五：上下文压缩

1. 发送一段足够长的多轮上下文。
2. 展示压缩节点、摘要 Artifact 和覆盖 Event 范围。
3. 刷新后继续追问，确认目标、约束、修改文件和未解决问题仍可见。

## 演示收尾

- 强调 Event 是唯一执行事实源。
- 强调模型只能建议 Action，Runtime 决定权限、审批和终止。
- 明确展示内容来自 Mock/Demo 还是真实模型。
