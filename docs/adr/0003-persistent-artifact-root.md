# ADR-0003：Artifact 内容独立于 Workspace 生命周期

> 状态：Accepted
> 日期：2026-11-28

## Context

V1-07 将 Artifact 内容写入 Workspace 临时目录，并把元数据持久化到 PostgreSQL。
Workspace 生命周期要求 Run 终态后清理临时目录，而 V1-08 API 要求终态后仍能查询和
下载 Artifact。两者直接冲突。

继续保留 Workspace 会延迟清理并扩大文件安全边界；把 Artifact 写入数据库会绕过现有
4 MiB 内容存储、SHA-256 和本地文件 Adapter。

## Decision

Artifact 内容使用独立于 Workspace 的持久本地 Root：

```text
<artifact_root>/<run_id>/<artifact_id>.bin
```

`LocalArtifactWriter` 只依赖 Artifact Root、ID Factory 和 Clock，不再依赖
WorkspaceHandle。Workspace `destroy` 删除临时仓库，不删除 Artifact Root。
PostgreSQL `agent_artifacts` 继续是元数据事实源，`storage_ref` 只保存安全相对文件名。

配置要求 `artifact_root` 与 `workspace_root` 分离。读取前验证 Artifact 属于指定 Run、
内容长度和 SHA-256，不向 API 返回宿主路径。

## Consequences

- Run 终态清理与 Artifact 下载不再冲突。
- 新增本地持久数据目录和对应配置；V1 暂不实现保留期、删除与远程对象存储。
- Sandbox、Summary Writer 和测试需改用新的 Run 级目录布局。
- 现有 V1-07 数据库元数据格式无需变更，但运行时文件布局变化需要新的迁移说明和
  集成测试。
- API、日志和错误仍不得暴露 Artifact Root。
