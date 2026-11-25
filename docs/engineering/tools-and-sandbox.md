# 工具与沙箱约束

> 状态：v0
> 目的：保证 Agent 工具可扩展、可追踪，并限制文件与进程风险

## 1. Tool Registry

每个工具注册项必须定义：

- 稳定名称。
- 作用描述。
- Pydantic 参数模型。
- 返回结果模型。
- 风险等级。
- 允许的权限模式。
- 超时预算。
- 最大输出大小。
- 是否需要 Artifact。
- 是否可能产生文件或进程副作用。

未注册工具、未声明字段和不符合 Schema 的参数默认拒绝。

## 2. 权限模式

```text
READ_ONLY
ASK
AUTO
DENY
```

- `READ_ONLY`：允许无副作用的读取和搜索。
- `ASK`：需要人工或策略审批后执行。
- `AUTO`：满足策略的受控操作可自动执行。
- `DENY`：始终拒绝。

V1 中工具权限采用白名单，不得通过模型文本自行提升权限。

## 3. V1 工具集

计划包含以下工具，具体 Schema 在实施阶段固化：

| 工具 | 作用 | 默认模式 |
|---|---|---|
| `list_files` | 在 Workspace 内列出文件 | READ_ONLY |
| `search_code` | 文本或符号搜索 | READ_ONLY |
| `read_file` | 读取受限行范围 | READ_ONLY |
| `apply_patch` | 在 Workspace 内应用统一 Diff | ASK 或受控 AUTO |
| `run_tests` | 运行允许的测试命令 | ASK 或受控 AUTO |
| `git_diff` | 查看 Workspace 变更 | READ_ONLY |

V1 不提供任意 Shell、后台常驻进程、网络下载和宿主机命令执行。

## 4. 路径安全

- 所有路径相对于 Workspace Root 解析。
- 拒绝绝对路径和路径穿越。
- 解析符号链接后再次检查真实路径。
- 隐藏文件、Git 元数据和宿主配置默认不可写。
- 修改前验证目标位于当前 Run 的 Workspace。
- 文件读取和补丁大小必须有上限。

## 5. 命令安全

- 命令使用参数数组，不通过 Shell 字符串执行。
- 只允许项目声明的测试和检查命令。
- 禁止网络访问、交互式命令和无限运行进程。
- 设置 CPU、内存、进程数、文件大小和墙钟超时。
- 超时后终止进程组并记录结果。
- 命令输出写入 Artifact，回填模型前执行摘要和截断。
- 拒绝读取宿主环境变量和密钥。

## 6. Workspace 生命周期

```text
创建临时目录或容器
-> 复制受控仓库快照
-> 运行 Agent
-> 收集 Patch、测试和 Trace
-> 用户确认导出
-> 销毁 Workspace
```

- 默认不直接在用户原仓库中修改。
- 每个 Run 使用独立 Workspace。
- Workspace 具有唯一 ID 和状态。
- 失败和取消也执行清理。
- 导出 Patch 前进行路径和 Diff 校验。

## 7. 沙箱实现

V1 优先采用 Docker 或等价隔离环境。

基础要求：

- 独立文件系统视图。
- 默认禁用网络。
- 非 root 用户。
- 只读系统依赖，Workspace 可写。
- 限制 CPU、内存、进程数和输出。
- 不挂载宿主机密钥、用户目录和 Docker Socket。
- 运行记录包含镜像版本和资源限制。

本地受限 Subprocess 只能用于开发调试，不能替代沙箱验收。

## 8. 工具结果

统一结果至少包含：

```text
status
summary
structured_data
artifact_ref
truncated
duration_ms
error_code
```

- 成功结果也不能无限追加到上下文。
- Artifact 保存完整日志，Observation 保存受控摘要。
- 二进制、超大文件和异常输出不直接进入 Prompt。
- 稳定字段使用 JSON，不要求模型解析自由文本控制流。

## 9. MCP 与扩展

V1 不实现 MCP。

后续接入 MCP 时必须：

- 继续经过统一 Tool Registry 和 Policy。
- 记录 Server、工具版本和生命周期。
- 限制网络和凭据范围。
- 对远程工具使用超时、重试和结果边界。
- 不允许 MCP 绕过本地审批和沙箱规则。
