# V1-05 Workspace 与 Sandbox 阶段报告

> 完成日期：2026-11-27
> 当前分支：`task/root/2026-11-25-repairpilot-bootstrap`
> 阶段设计：`docs/superpowers/specs/2026-11-27-v1-05-workspace-sandbox-design.md`
> 实施计划：`docs/superpowers/plans/2026-11-27-v1-05-workspace-sandbox.md`
> 完成标记：`v1.05-workspace-sandbox`

## 1. 阶段结果

V1-05 已建立真实 Workspace、路径安全和 Docker Sandbox，并把六个测试 Handler 替换为
可执行 Adapter：

```text
trusted repo_ref
-> isolated Git snapshot
-> Tool Registry / Policy
-> path-safe file tools
-> disabled-network Docker sandbox
-> Observation / bounded Artifact
```

交付内容：

- 可信 `repo_ref -> canonical source path` 映射和独立临时 Git 快照。
- Workspace 内部句柄、READY 生命周期、显式销毁与失败清理。
- 相对路径、Drive/UNC、父目录、隐藏项、敏感项、允许子树和符号链接防护。
- 真实 `list_files`、`search_code`、`read_file`、`apply_patch`、`run_tests`
  和 `git_diff` Handler。
- 一次性 Docker 容器执行，默认禁网、非 root、只读根文件系统、能力丢弃和资源限制。
- `pytest` / `python -m pytest` 命令前缀白名单、RunSpec 匹配和测试目标检查。
- 有界 stdout/stderr Artifact、SHA-256、Run ID 关联与 Observation 摘要。
- 稳定映射 `WORKSPACE_ESCAPE`、`WORKSPACE_UNAVAILABLE`、`SANDBOX_UNAVAILABLE`、
  `TOOL_TIMEOUT` 和 `TOOL_DENIED`。
- Local Unit、真实 Git Component 和真实 Docker Integration 测试。

## 2. 主要提交

| Commit | 内容 |
|---|---|
| `2a56721` | Workspace 与 Sandbox 设计 |
| `b552f18` | 任务级实施计划 |
| `a5168dc` | 工具稳定错误与统一超时 |
| `442274f` | 可信来源临时 Workspace |
| `451ed8d` | 路径穿越与符号链接防护 |
| `adf19c9` | 有界文件读取与搜索 |
| `15085b1` | 有界 Artifact 存储 |
| `f0e5653` | 修正 `.gitignore` 并补入 Artifact Adapter |
| `0081650` | Docker Sandbox、命令白名单和 `run_tests` |
| `b23bbd9` | 真实 Handler wiring、Component 与 Docker Integration |

## 3. 实现结构

```text
src/repairpilot/adapters/workspace/
├── handles.py          # WorkspaceRef -> 内部宿主路径
├── snapshot.py         # 可信来源 Git 快照
├── paths.py            # 统一路径策略
└── local_workspace.py  # WorkspaceProvider 生命周期

src/repairpilot/adapters/tools/
├── files.py            # list/search/read
├── git.py              # patch/diff
├── tests.py            # run_tests
└── wiring.py           # 固定六工具 Handler 映射

src/repairpilot/adapters/sandbox/
├── policy.py           # 测试命令与目标白名单
└── docker.py           # 一次性 Docker 执行

src/repairpilot/adapters/artifacts/local.py
└── 有界 Artifact 内容存储
```

Domain 和 Runtime 没有导入 Docker、Adapter 或宿主文件系统实现。Adapter 只通过现有
Registry Handler 边界接收已验证参数和 `AgentRun`。

## 4. 开发与使用说明

### 4.1 构建 Sandbox 镜像

```powershell
Set-Location E:\Projects\repairpilot
docker build -t repairpilot-sandbox:py314-v1 docker/sandbox
docker image inspect repairpilot-sandbox:py314-v1 --format "{{.Id}}"
```

本次实际镜像 ID：

```text
sha256:656f668333128417d9cbc4f463a48fa0ec6399142fa735cae85a5a3dbaa17db2
```

镜像预装 Python 3.14、Git 和 pytest 9.2.0。V1-05 不在运行阶段安装 Workspace 项目
依赖，也不允许 Sandbox 联网。

### 4.2 装配真实 Handler

可信构造层需要共享同一个 `WorkspaceHandleStore`：

```python
handles = WorkspaceHandleStore()
workspaces = LocalWorkspaceProvider(
    sources={"fixture": source_path},
    workspace_root=workspace_root,
    handles=handles,
    clock=clock,
    id_factory=id_factory,
)
artifacts = LocalArtifactWriter(
    handles=handles,
    id_factory=id_factory,
    clock=clock,
)
sandbox = DockerSandboxProvider(
    handles=handles,
    artifacts=artifacts,
    image="repairpilot-sandbox:py314-v1",
    limits=limits,
)
handlers = build_real_tool_handlers(
    read_tools=WorkspaceReadHandlers(handles),
    git_tools=WorkspaceGitHandlers(handles),
    test_tools=WorkspaceTestHandlers(
        sandbox=sandbox,
        policy=TestCommandPolicy(),
    ),
)
```

`repo_ref` 必须来自 `sources`，不能由模型直接提供宿主路径。`apply_patch` 和
`run_tests` 继续默认 `ASK`；确定性 Component 或显式受控运行通过
`ToolRegistry(auto_enabled_tools=...)` 放行。

### 4.3 Sandbox Port 变化

Artifact 必须关联真实 Run，因此 `SandboxProvider.execute()` 新增必填
`run_id: UUID` 参数：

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

`run_id` 不进入容器命令、日志或 Trace，只用于 Artifact 元数据。

## 5. 实际验证

| 命令 | 实际结果 |
|---|---|
| `docker build -t repairpilot-sandbox:py314-v1 docker/sandbox` | 成功 |
| `docker image inspect repairpilot-sandbox:py314-v1 --format "{{.Id}}"` | 返回上述镜像 ID |
| `uv sync --all-groups` | 通过 |
| `uv run ruff format --check .` | 通过 |
| `uv run ruff check .` | 通过 |
| `uv run ty check --python .venv --project . src` | 通过 |
| `uv run pyright` | `0 errors, 0 warnings, 0 informations` |
| `uv run lint-imports` | 5 个契约全部 KEPT |
| `uv run pytest tests/unit tests/contract tests/component -q` | `178 passed, 1 skipped` |
| `uv run pytest tests/integration -q -m integration` | `1 passed` |
| `git diff --check` | 通过 |

Windows 本地跳过了“创建符号链接”测试，因为当前用户没有创建符号链接权限；Linux CI
会执行该测试。其余路径穿越、隐藏项、敏感项和允许子树测试均已通过。

Integration 使用真实临时 Git 仓库和真实 Docker 容器完成：

1. 运行失败测试并观察退出码 1。
2. 通过 Registry 应用 Patch。
3. 复测通过并返回 Artifact ID。
4. 读取受限 Git Diff。
5. 确认来源仓库未变化。
6. 销毁 Workspace 并确认仓库与 Artifact 目录被清理。

## 6. 与计划偏差

- 设计阶段发现 Artifact 无法从旧 Sandbox Port 获得真实 Run ID；经用户确认，
  `execute()` 增加显式 `run_id`，没有使用 `workspace_id` 代替。
- `.gitignore` 原有的 `artifacts/` 误忽略源码包；改为仅忽略根级 `/artifacts/`，
  并以独立修复提交补入 Adapter。
- Windows Git 文本换行导致 Patch Check 失败；Apply 使用 `--ignore-whitespace`，
  内容不匹配仍由 `--check` 拒绝。
- 符号链接测试在当前 Windows 权限下 skip，保留 Linux CI 实际覆盖。

## 7. 已知限制

- Sandbox 镜像不支持自动安装 Workspace 第三方依赖；V1-05 只覆盖最小 Python/pytest
  仓库。
- Artifact 仅为本地临时内容，不提供跨进程持久化保证；Artifact 元数据持久化属于
  V1-07。
- `run_tests` 只支持 `pytest` 和 `python -m pytest`，不提供任意 Shell 或 Runner。
- 当前没有 Run API 或 CLI Run，真实 Handler 依赖可信 Application 装配。
- 文件 Handler 在宿主临时快照内执行，依赖严格 Path Guard 和单 Run 串行语义；
  完整容器内文件协议仍属于后续强化方向。

## 8. 源码阅读顺序

1. `src/repairpilot/adapters/workspace/handles.py`
2. `src/repairpilot/adapters/workspace/snapshot.py`
3. `src/repairpilot/adapters/workspace/local_workspace.py`
4. `src/repairpilot/adapters/workspace/paths.py`
5. `src/repairpilot/adapters/tools/files.py`
6. `src/repairpilot/adapters/tools/git.py`
7. `src/repairpilot/adapters/artifacts/local.py`
8. `src/repairpilot/adapters/sandbox/policy.py`
9. `src/repairpilot/adapters/sandbox/docker.py`
10. `src/repairpilot/adapters/tools/tests.py`
11. `src/repairpilot/adapters/tools/wiring.py`
12. `tests/integration/workspace/test_workspace_sandbox.py`

## 9. 手动失败实验

移除 Docker 参数中的 `--network none`：

```powershell
uv run pytest tests/unit/adapters/sandbox/test_docker.py -q
```

预期 Docker 硬参数测试失败；恢复后应通过。

把 Path Guard 中 `..` 检查移除：

```powershell
uv run pytest tests/unit/adapters/workspace/test_paths.py -q
```

预期路径穿越测试失败；恢复后应通过。
