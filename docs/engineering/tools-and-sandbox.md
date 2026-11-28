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
| `read_file` | 读取受限行范围；省略结束行时最多读取 500 行 | READ_ONLY |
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
- 路径使用 `/` 分隔的 Workspace 相对格式；拒绝 Windows Drive、UNC、反斜杠、
  NUL、路径替代流和 `.`/`..` 滥用。
- 默认拒绝隐藏文件、`.git/`、`.repairpilot/`、`.env`、私钥与凭证路径；
  `RunSpec.allowed_paths` 非空时继续限制到允许子树。
- `search_code.glob` 同样经过相对路径检查，不能借通配符越过 Root 或命中隐藏元数据。

## 5. 命令安全

- 命令使用参数数组，不通过 Shell 字符串执行。
- 只允许项目声明的测试和检查命令。
- 禁止网络访问、交互式命令和无限运行进程。
- 设置 CPU、内存、进程数、文件大小和墙钟超时。
- 超时后终止进程组并记录结果。
- 命令输出写入 Artifact，回填模型前执行摘要和截断。
- 拒绝读取宿主环境变量和密钥。
- Test Handler 只接受可信配置中的 `pytest` 或 `python -m pytest` 前缀，并必须与
  `RunSpec.test_command` 匹配；目标只能是 Workspace 相对测试路径或 Pytest Node ID。
- Sandbox 完整输出写入 Artifact，回填模型的 stdout/stderr 仅保留末尾 8,000 字符。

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
- `repo_ref` 是可信构造映射的逻辑 ID，不接受任意宿主路径。
- 快照来自来源仓库的指定 Commit；未指定时固定当时 `HEAD`，不复制未提交改动。
- 克隆后移除 `origin`，Git 子进程禁用系统/全局配置和交互提示。

## 7. 沙箱实现

V1 优先采用 Docker 或等价隔离环境。

V1-05 的默认镜像定义为 `docker/sandbox/Dockerfile`，标签为
`repairpilot-sandbox:py314-v1`；运行阶段只使用已构建的本地镜像，不联网安装依赖。

基础要求：

- 独立文件系统视图。
- 默认禁用网络。
- 非 root 用户。
- 只读系统依赖，Workspace 可写。
- 限制 CPU、内存、进程数和输出。
- 不挂载宿主机密钥、用户目录和 Docker Socket。
- 运行记录包含镜像版本和资源限制。

当前一次性容器参数包括：

- `--network none`、`--read-only`、`--cap-drop ALL` 和
  `--security-opt no-new-privileges`。
- POSIX 非 root 宿主沿用当前 UID/GID；Windows 或 root 宿主回退到镜像用户
  `10001:10001`。
- 只挂载当前 Run 的临时仓库到 `/workspace`，`/tmp` 使用有界 tmpfs。
- 限制 CPU、内存、PID、文件大小与打开文件数；默认墙钟上限为 600 秒。
- 超时后终止 Docker CLI 并按唯一容器名强制删除容器。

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
- 成功 `apply_patch` 同步写入 `PATCH` Artifact，并将 ID 关联到 Run Outcome。
- `SandboxProvider.execute()` 显式接收 `run_id`，Artifact 的 `run_id` 必须对应当前
  Agent Run；`workspace_id` 只用于定位隔离目录。
- 本地 Artifact 单个内容上限为 4 MiB，存储引用只暴露 Artifact 文件名，不包含宿主
  或 Workspace 绝对路径。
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
