# RepairPilot V1 发布报告

> 发布日期：2026-11-28
> 版本：V1 Core Harness
> 分支：`task/root/2026-11-25-repairpilot-bootstrap`
> 发布标签：`v1.09-v1-release`

## 1. 发布结论

RepairPilot V1 已完成：

- 在隔离 Python Mini 仓库中执行结构化多轮 Agent Loop。
- 通过受控 Tool Registry、Workspace、Docker Sandbox 和测试反馈完成修复。
- 持久化 Run、Event、Checkpoint、Artifact 和幂等记录。
- 支持检查点恢复、协作取消、CLI 和本地 FastAPI。
- 支持通用 OpenAI-compatible Provider。
- 完成 20 个确定性任务和 B0/B1/B2 评测。
- 真实 DeepSeek Flash 模型完成至少一个修复任务。

V1 是本地开发和学习用 Harness，不声称生产可用、远程多租户能力或真实业务收益。

## 2. 验证基线

| 门禁 | 结果 |
|---|---|
| Unit + Contract + Component | `321 passed, 1 skipped` |
| Integration | `24 passed` |
| Mock Evaluation | `60/60 COMPLETED` |
| Real Model Evaluation | `1/1 COMPLETED` |
| Ruff / format | 通过 |
| ty | 通过 |
| Pyright | `0 errors, 0 warnings, 0 informations` |
| import-linter | 5 个契约全部 KEPT |
| Alembic check | No new upgrade operations detected |
| `git diff --check` | 通过 |

Windows 当前用户无法创建符号链接，因此符号链接测试在本机跳过；Linux CI 会执行。

## 3. Mock 评测结果

稳定报告：

- `evaluation/reports/v1-mock.json`
- `evaluation/reports/v1-mock.md`

结果：

| Baseline | 任务数 | 完成 |
|---|---:|---:|
| B0 Fixed Oracle | 20 | 20 |
| B1 Single Prompt | 20 | 20 |
| B2 RepairPilot Loop | 20 | 20 |

所有 case 均使用真实 Docker Sandbox 运行测试命令。B0 是 Oracle 管线基线；B1/B2 的
Mock 结果用于确定性回归，不代表真实模型智能能力。

## 4. 真实模型结果

稳定报告：

- `evaluation/reports/v1-real-model.json`
- `evaluation/reports/v1-real-model.md`

运行配置：

| 项目 | 值 |
|---|---|
| Provider | OpenAI-compatible |
| Model | `deepseek-flash` |
| Temperature | `0.0` |
| Thinking | `disabled` |
| JSON Mode | `true` |
| Task | `null-guard` |
| Baseline | B2 RepairPilot Loop |

结果：

| 指标 | 值 |
|---|---:|
| 状态 | `COMPLETED` |
| 测试通过 | true |
| Patch 已应用 | true |
| 修改文件正确 | true |
| 模型调用 | 5 |
| 工具调用 | 4 |
| 输入 Token | 3,783 |
| 输出 Token | 293 |
| 延迟 | 55,088 ms |
| 成本 | `null`（未配置单价） |

执行路径为 `list_files -> read_file -> apply_patch -> run_tests -> FINISH`，原仓库不变，
Patch Artifact 和测试证据可追溯。

## 5. 基线说明

- **B0**：直接应用参考 Patch，验证 Fixture、Docker、测试和报告管线。
- **B1**：一次 Provider 调用生成一个 `apply_patch` Action，应用后测试，不进行多轮反馈。
- **B2**：现有 RepairPilot Agent Loop，使用多轮上下文、工具、测试反馈和完成验证。

Mock B0/B1/B2 均按固定任务输入运行；真实 Provider 报告采用同一请求、任务、预算和
Sandbox 配置。

## 6. 失败分析

最终发布运行没有失败 case。开发真实模型路径时发现并修复了以下兼容问题：

- `deepseek-flash` 默认 Thinking Mode 会先消耗 reasoning Token，需显式关闭。
- 部分模型会返回自由文本再附 JSON，启用 OpenAI-compatible JSON Mode 后稳定。
- 模型可能以完整测试命令填充 `run_tests.targets`；在精确匹配 RunSpec 时按空 targets
  安全处理。
- `read_file` 原先强制结束行；现支持省略时最多读取 500 行。
- 受限 `allowed_paths` 下仍需允许安全列出根目录，但不得返回允许子树外内容。

## 7. 已知限制

- 真实模型只按 V1 要求完成一个任务，不足以证明普遍修复能力。
- Mock B0/B1/B2 不是不同模型的智能能力对比。
- DeepSeek 峰谷和缓存价格无法由当前单组 input/output 单价准确表达。
- Provider 输出、可用功能和 usage 字段依赖服务端兼容性。
- Workspace 恢复要求同一本地 Workspace Root 和未清理快照。
- 同步 HTTP、本地 Artifact、单 worker 幂等仍面向本地使用。
- 审批交互、SSE、浏览器控制台和后台任务属于 V1.5。

## 8. 复现入口

```powershell
docker build -t repairpilot-sandbox:py314-v1 docker/sandbox
docker compose up -d postgres
$env:REPAIRPILOT_DATABASE_URL = "postgresql+asyncpg://repairpilot:repairpilot@127.0.0.1:5433/repairpilot_test"
uv run alembic upgrade head
uv run pytest tests/unit tests/contract tests/component -q
uv run pytest tests/integration -q -m integration
uv run repairpilot eval --suite v1 --provider-profile mock
```

真实模型复现还要求正确配置 `.env` 中的模型 Base URL、API Key、模型名、Thinking 和
JSON Mode；密钥不得提交或写入报告。
