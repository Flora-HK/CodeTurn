# RepairPilot V1-05 Workspace 与 Sandbox 设计

> 状态：已确认，实施中
> 日期：2026-11-27
> 阶段：V1-05 Workspace 与 Sandbox
> 实施基线：`v1.04-tool-registry`

## 1. 目标

V1-05 把现有 Tool Registry 后方的测试 Handler 替换为受控的真实实现，并建立隔离
Workspace 与 Docker 命令沙箱：

```text
已登记 repo_ref
-> 临时 Workspace 快照
-> Tool Registry / Policy
-> 路径策略与文件 Handler
-> 受限 Docker 测试命令
-> Observation / Artifact
```

阶段完成后应能证明：

- 原仓库不被直接修改，每个 Workspace 有独立临时副本和明确生命周期。
- 六个工具只访问 Workspace Root，拒绝绝对路径、路径穿越和符号链接逃逸。
- 测试命令由参数数组执行，不经过 Shell，且只匹配 RunSpec 与可信白名单。
- 命令默认禁网，并以非 root、只读根文件系统、资源限制和墙钟超时运行。
- 完整命令输出只进入有上限的 Artifact，Observation 只回填受控摘要。
- 文件写入和测试进程只通过现有 Tool Registry 与 Policy 执行。

V1-05 不实现 Context Compaction、EventStore/Checkpoint 持久化、Run API、真实模型、
评测任务或 V1.5 审批交互。

## 2. 已确认决策

### 2.1 仓库来源采用可信映射

`WorkspaceSpec.repo_ref` 是逻辑标识，不是任意宿主路径。Workspace Adapter 在构造时
接收可信的 `repo_ref -> canonical source path` 映射：

- 只接受映射中已登记的 `repo_ref`。
- 源路径在构造时解析为真实目录并固定；每次创建前再次确认目录未变为符号链接。
- 未知或失效来源以稳定错误拒绝，不尝试把 `repo_ref` 当路径解释。
- 测试和未来 CLI/API 只能向可信构造层提供该映射，模型参数不能修改它。

### 2.2 Workspace 使用独立临时快照

Workspace Adapter 在受控临时根目录下创建每个 Run 的独立目录，并从已登记来源
克隆快照：

- `base_commit` 存在时必须解析为来源仓库中的完整 Commit。
- `base_commit` 不存在时使用来源仓库当时的 `HEAD` Commit。
- 快照不包含来源仓库的未提交改动，避免隐式复制宿主状态。
- 克隆后移除 `origin`，不保留源路径、凭据或宿主 Git 配置。
- `WorkspaceRef` 继续保持不含宿主路径；Adapter 内部以 `workspace_id` 维护句柄映射。
- 创建失败、显式销毁和集成测试结束清理都必须删除临时目录；普通测试断言失败
  属于可继续修复的执行结果，不触发 Workspace 销毁。

临时副本应位于受控基础目录下，并通过注入参数支持测试使用隔离临时目录。日志、
Trace 和异常只记录 `workspace_id`，不记录宿主绝对路径。

### 2.3 文件操作在宿主快照内受控执行，命令在 Docker 中执行

采用的边界：

- `list_files`、`search_code`、`read_file`、`apply_patch` 和 `git_diff` 由 Adapter
  在宿主临时快照内执行，所有入口先经过统一路径策略。
- `run_tests` 把受限命令交给 Docker 执行，只挂载当前临时快照。
- 文件 Handler 同样必须由 Tool Registry 调度，不能由模型或调用方直接获得。
- Docker 使用一次性容器；每次命令结束后删除，不留下后台进程。

宿主侧文件操作避免把二进制文件内容穿过容器协议，也使路径错误可稳定映射为
`WORKSPACE_ESCAPE`。命令执行使用 Docker，满足默认禁网和资源隔离要求。

未采用“全部文件操作也放入常驻容器”的方案：它需要新增容器文件传输接口或常驻
控制进程，超出当前最小 Port 和阶段范围。未采用本地 Subprocess 作为测试命令后端：
工程文档明确它不能替代沙箱验收。

## 3. 组件与依赖

```text
src/repairpilot/domain/
├── errors.py                  # 补齐 Workspace/Sandbox 稳定错误
└── workspace.py               # 仅在测试证据要求时收紧 Workspace 契约

src/repairpilot/adapters/workspace/
├── local_workspace.py         # 来源映射、临时快照和生命周期
├── handles.py                 # WorkspaceRef -> 内部宿主句柄
└── paths.py                   # 统一路径策略

src/repairpilot/adapters/sandbox/
├── docker.py                  # 参数数组、限制和一次性容器执行
└── policy.py                  # 测试命令前缀与目标校验

src/repairpilot/adapters/tools/
├── files.py                   # list/search/read
├── git.py                     # patch 与 diff
├── tests.py                   # run_tests
└── wiring.py                  # 可信构造和 Registry Handler 映射

src/repairpilot/adapters/artifacts/
└── local.py                   # 有界 Artifact 内容写入与引用
```

Adapter 可以依赖 Domain、Ports 和标准库；Runtime 继续只依赖 Domain、Ports 和自身
轻量对象。`ArtifactWriter` 是 Adapter 内部协作能力，不新增第五个顶层 Port。

## 4. Workspace 生命周期

```text
create(spec)
-> 查找可信来源
-> 创建临时目录
-> 克隆并固定 Commit
-> 清理远程和宿主配置
-> 登记内部句柄
-> WorkspaceRef(READY)

destroy(ref)
-> 查找句柄
-> READY -> STOPPING
-> 删除临时目录与 Artifact 目录
-> WorkspaceRef(DESTROYED)
```

任何创建或清理异常都不得暴露宿主路径。未知句柄、重复销毁和清理失败使用稳定错误，
不伪造未定义的 Workspace 状态转换。

## 5. 路径策略

所有 Handler 的路径参数都必须满足：

1. 非空、相对路径、使用工作区相对分隔格式。
2. 拒绝绝对路径、Windows Drive/UNC 路径、NUL、父目录段和可疑路径替代流。
3. 对已存在目标解析真实路径，确认仍位于 Workspace Root。
4. 对新建目标逐级确认父目录，不穿过已有符号链接。
5. `RunSpec.allowed_paths` 非空时，再限制在允许子树内。
6. 读取、搜索和 Patch 只接受 UTF-8 文本，并执行已登记大小上限。

`allowed_paths` 本身和 `search_code` 的 `glob` 也必须通过相对路径检查；不得借
通配符表达父目录、绝对路径或 Workspace 之外的目标。

默认拒绝读取和写入以下内容：

- `.git/`、`.repairpilot/` 和 Workspace Artifact 目录。
- 隐藏文件与隐藏目录。
- `.env`、私钥、凭证文件和常见宿主配置文件。
- 符号链接及任何解析后越出 Root 的目标。

`list_files` 的 `include_hidden=true` 最多显示安全的相对名称，不改变上述读取和写入
拒绝规则。`search_code` 跳过符号链接、隐藏目录、二进制和超大文件。

`apply_patch` 在应用前解析 Unified Diff 的路径头并逐个执行路径策略，然后先运行
`git apply --check`，成功后才应用。Git 子进程使用参数数组，并禁用系统/全局配置、
外部 Diff 和交互提示。

## 6. 真实工具 Handler

六个 Handler 接收已校验参数和 `AgentRun`，通过内部身份映射取得对应 Workspace：

| 工具 | V1-05 行为 |
|---|---|
| `list_files` | 有界枚举文件与目录，默认跳过隐藏项 |
| `search_code` | 有界文本搜索，返回路径、行号和短预览 |
| `read_file` | 读取不超过 500 行的 UTF-8 文本范围 |
| `apply_patch` | 路径校验后检查并应用单个 Unified Diff |
| `run_tests` | 运行匹配白名单的 RunSpec 测试命令 |
| `git_diff` | 输出有界工作区 Diff，可含受限未跟踪文件 |

Handler 不接收宿主路径，不能绕过 Registry。Registry 需要保留
`ToolExecutionFailure.code`，使路径、超时和沙箱不可用映射为稳定错误，而不是统一
退化为 `TOOL_EXECUTION_FAILED`。

## 7. 测试命令与 Docker 政策

为让 Sandbox 生成的 Artifact 正确关联 Run，`SandboxProvider.execute()` 显式接收
`run_id: UUID`：

```python
async def execute(
    workspace: WorkspaceRef,
    run_id: UUID,
    command: tuple[str, ...],
    *,
    timeout_seconds: int,
    max_output_bytes: int,
) -> CommandResult: ...
```

`run_id` 只用于 Artifact 元数据，不进入容器参数或日志。该参数是 V1-05 对 V1-02
最小 Port 的已确认契约扩展。

`run_tests` 只接受可信构造配置中的命令前缀白名单，并必须与
`AgentRun.spec.test_command` 完全匹配。V1-05 的默认白名单只包含 `pytest` 和
`python -m pytest`。支持的目标只能是 Workspace 内相对测试路径或 Pytest Node ID；
拒绝额外选项、Flag、绝对路径和路径穿越。

实际命令为：

```text
RunSpec.test_command + validated targets
```

命令以 tuple 参数传入 Sandbox，不拼接 Shell 字符串。请求超时取工具参数与 Sandbox
配置的较小值，最大不超过 600 秒。

Docker 基础政策：

- 固定镜像标签并在阶段报告中记录实际镜像 ID。
- `--network none`。
- 非 root 用户。
- 只读容器根文件系统，仅 `/workspace` 和必要临时目录可写。
- 限制 CPU、内存、PID、文件大小、打开文件数和输出大小。
- 丢弃 Linux capabilities，启用 `no-new-privileges`。
- 不挂载宿主用户目录、密钥、Docker Socket 或其他宿主路径。
- 超时后删除一次性容器，不遗留后台进程。

V1-05 不安装 Workspace 项目依赖。测试镜像预装 Python 与固定版本 pytest；需要额外
依赖的仓库属于后续环境构建能力，不在本阶段静默联网安装。

## 8. Artifact 与输出

完整 stdout/stderr 写入 Workspace 之外的 Run Artifact 目录，单个 Artifact 有硬上限。
Handler 和 Sandbox 只返回摘要、截断标记与 Artifact ID：

- 摘要不包含完整环境变量、Token、认证头、完整请求正文或宿主路径。
- 超限输出截断并标记 `truncated=true`。
- Artifact 内容不自动回填 Prompt。
- V1-05 只提供本地有界实现，不实现数据库元数据或跨进程持久化保证。

## 9. 稳定错误

本阶段补齐并映射：

| 场景 | ErrorCode |
|---|---|
| 路径逃逸 | `WORKSPACE_ESCAPE` |
| 来源不存在或 Workspace 创建/销毁失败 | `WORKSPACE_UNAVAILABLE` |
| Docker 不可用或容器启动失败 | `SANDBOX_UNAVAILABLE` |
| 命令超时 | `TOOL_TIMEOUT` |
| 未匹配 RunSpec/白名单的命令或目标 | `TOOL_DENIED` |

Event ErrorCode 快照、单元测试和阶段报告必须同步更新。

## 10. 测试策略

Unit：

- 可信 `repo_ref` 映射、未知来源、固定 Commit 和源仓库不变。
- 创建失败与销毁路径的临时目录清理。
- 绝对路径、Drive/UNC、`..`、符号链接、隐藏项和 `allowed_paths`。
- 六个 Handler 的成功、边界和失败映射。
- Patch 路径头检查、检查失败不写入和成功后 Diff。
- RunSpec/白名单匹配、非法目标和 Docker 参数构造。
- 禁网、非 root、资源限制、超时、输出上限和 Artifact 截断。

Component：

- 只读 Handler 通过 Registry/POLICY 成功。
- 写/测试 Handler 默认 ASK，不产生副作用。
- 显式可信 AUTO 后完成 Patch -> Test -> Diff 闭环。

Integration：

- 在临时 Fixture 仓库中创建 Workspace，验证原仓库不变。
- Docker 内运行通过和失败测试，校验退出码、超时和摘要。
- 路径穿越与符号链接逃逸在 Handler 入口被拒绝。
- 销毁 Workspace 后临时内容被清理。

## 11. 非目标

- Context Compaction、Token 估算或检索增强。
- EventStore/Checkpoint/Artifact 元数据持久化、恢复、租约和取消。
- Run API、CLI Run、认证、幂等、SSE 或控制台。
- 人工审批界面及 ASK 后继续执行。
- 真实模型 Provider、20 个评测任务和最终 V1 发布。
- 任意 Shell、后台任务、网络访问、依赖安装、MCP、Hooks 或 Skills。

## 12. 验收

- 原仓库在全部成功、失败和超时场景中保持不变。
- 六个真实 Handler 只通过 Registry/Policy 调用。
- 非法路径、符号链接、非法命令和目标全部被拒绝。
- 测试命令在默认禁网的 Docker 中执行，超时和输出均受限。
- 完整日志写入 Artifact，Observation 只含摘要和引用。
- Domain/Runtime 依赖门禁保持通过。
- Unit、Contract、Component、Docker Integration、Ruff、ty、Pyright、
  import-linter 与 `git diff --check` 全部通过。
- README、roadmap、progress、tools-and-sandbox 和阶段报告同步更新，阶段完成后打
  `v1.05-workspace-sandbox` 标签。

## 13. 已知风险

- Windows Docker Desktop 的绑定挂载权限和文件模式可能与 Linux 不同，集成测试需要
  覆盖实际写文件与 Patch。
- Docker 输出通过宿主 CLI 收集，必须同时限制摘要、Artifact 和读取缓冲，防住超时
  前后瞬时大输出。
- 预装测试镜像只支持最小 Python 仓库；依赖安装和镜像构建缓存属于后续能力。
- 宿主侧文件 Handler 依赖严格路径检查和单 Run 串行假设；不能用“临时副本”替代
  路径防护。
