# CodeTurn 工具、Workspace 与 Sandbox

## 权限

- CHAT Session 不开放仓库工具。
- PROJECT Session 默认 EDIT Capability，但 Tool 自身仍经过 Policy。
- 只读工具默认 `ALLOW`。
- Patch 和测试默认 `ASK`。
- 未注册工具、非法参数和越权工具默认 `DENY`。

## 内置工具

| 工具 | 风险 | 默认策略 |
|---|---|---|
| `list_files` | READ | ALLOW |
| `search_code` | READ | ALLOW |
| `search_repository` | READ | ALLOW |
| `read_file` | READ | ALLOW |
| `git_diff` | READ | ALLOW |
| `apply_patch` | WRITE | ASK |
| `run_tests` | PROCESS | ASK |

任意 Shell 不在首版范围。

`search_repository` 使用 Repository Map、BM25、双 Dense、RRF 和 BGE Rerank，经过相同
Registry、Schema、Policy、预算、取消和路径守卫。参数只允许 query、limit、paths、language
和 include_tests；返回结果包含文件/行号/符号、通道排名、降级状态，并引用
`REPOSITORY_INDEX`、`REPOSITORY_MAP` 和 `SEARCH_EVIDENCE` Artifact。结果文本是
untrusted evidence。

## Workspace

Project Session 从允许根目录和 Git Commit 创建隔离 Snapshot：

```text
CREATING → READY → UNAVAILABLE / DESTROYED / FAILED
```

- 移除 `origin`。
- 后续 Turn attach 同一 Workspace。
- Turn 完成后在隔离仓库内创建快照 Commit。
- Session 归档保留 Workspace；删除 Session 才销毁。
- 来源仓库始终不直接修改。

## 路径安全

拒绝绝对路径、路径穿越、Windows Drive、UNC、ADS、隐藏元数据敏感路径和符号链接逃逸。
`allowed_paths` 非空时只能操作指定子树。

## Sandbox

Sandbox 按 Tool Call 创建，默认：

- `--network none`
- 非 root
- 只读根文件系统
- 仅挂载当前 Workspace
- 限制 CPU、内存、PID、文件大小、打开文件数和墙钟时间
- 丢弃 Capability，启用 `no-new-privileges`

测试命令必须是 Project Session 声明的 `pytest` 或 `python -m pytest` 前缀。目标参数不能
注入额外选项或路径逃逸。

原始 stdout/stderr 进入 Artifact，回填 Observation 只保留末尾受控摘要。

## Repository 索引

- 索引和模型缓存必须位于 Workspace 外。
- 文件扫描排除隐藏路径、凭证、symlink/junction、二进制、vendor/generated/build/dist 等。
- 同一 Workspace 同时只允许一个构建者；正文索引持久化在 SQLite，查询只读已提交 generation。
- manifest 不变时复用；文件变化时增量更新；索引损坏或配置版本变化时完整重建。
- 评测扫描可显式排除 `docs/`、`evaluation/`、`web/`，避免查询数据或异构语料污染 Python 检索基线。

## 扩展

`ToolProvider`、`RepositorySearch`、Embedding/Reranker Port 和 `SkillSource` 已定义契约。MCP Tool 必须使用命名空间
并经过相同 Schema、Policy、审批、超时和 Artifact 规则。Skill 只提供 Context，不执行代码。
