# V1-09 评测与 V1 发布阶段报告

> 完成日期：2026-11-28
> 当前分支：`task/root/2026-11-25-repairpilot-bootstrap`
> 阶段设计：`docs/superpowers/specs/2026-11-28-v1-09-evaluation-and-release-design.md`
> 实施计划：`docs/superpowers/plans/2026-11-28-v1-09-evaluation-and-release.md`
> 完成标记：`v1.09-v1-release`

## 1. 阶段结果

V1-09 完成通用模型接入、20 个任务数据集、三组基线、真实模型验收和 V1 发布。

交付：

- 通用 OpenAI-compatible Provider、可选 Thinking/JSON Mode 和 Token 成本计算。
- Provider Profile 配置与 API/CLI 合法性检查。
- 成功 Patch 自动写入 `PATCH` Artifact，并关联 Run Outcome。
- EvaluationTask、Fixture Loader 和隔离 Git 仓库构建。
- 20 个确定性修复任务、参考 Patch、Mock Actions。
- B0 Oracle、B1 Single Prompt、B2 Agent Loop。
- JSON/Markdown 报告、稳定失败分类和受控 trace。
- `repairpilot eval` 全量 Mock/显式真实模型入口。
- DeepSeek Flash 真实修复闭环。
- V1 发布报告和长期工程文档回写。

## 2. 主要提交

| Commit | 内容 |
|---|---|
| `4148690` | OpenAI-compatible Provider |
| `3581219` | Provider Profile 装配 |
| `ecdabaf` | Patch Artifact |
| `04d0397` | Evaluation Models/Loader/Fixture Builder |
| `18d0e0b` | 20 个确定性任务 |
| `cb138d0` | B0/B1 |
| `a72a106` | B2/Runner/Report |
| `069a78c` | eval CLI 与全量 Mock Docker |
| `a02aa15` | 真实模型验收门禁 |
| `cbe59d3` | DeepSeek Flash 真实修复与兼容修复 |

## 3. 实现结构

```text
src/repairpilot/evaluation/
├── models.py       # Task/Category 契约
├── loader.py       # Manifest 校验
├── fixtures.py     # 临时 Git Fixture
├── baselines.py    # B0/B1/B2
├── runner.py       # 调度和报告数据
├── runtime.py      # 真实 Docker 评测 Workspace
└── cli.py          # eval 用例
```

数据集位于 `evaluation/tasks/`，稳定报告位于 `evaluation/reports/`。

## 4. 实际验证

| 命令 | 实际结果 |
|---|---|
| `uv run pytest tests/unit tests/contract tests/component -q` | `321 passed, 1 skipped` |
| `uv run pytest tests/integration -q -m integration` | `24 passed` |
| `uv run repairpilot eval --provider-profile mock` | 60/60 COMPLETED |
| 真实 DeepSeek Flash 单任务 | 1/1 COMPLETED |
| Ruff / ty / Pyright / import-linter | 全部通过 |
| Alembic check | 无新迁移 |

## 5. 与计划偏差

- 真实模型接入暴露 Thinking Mode 默认开启，最终增加可选 `MODEL_THINKING`。
- 增加可选 JSON Mode，避免模型输出说明文字包装 Action。
- Agent 系统提示补齐 Action Schema 和六个工具契约。
- `read_file` 支持省略结束行，默认最多 500 行。
- `run_tests.targets` 识别并去除与 RunSpec 完全相同的冗余完整命令。
- `allowed_paths` 下允许安全列出 Workspace 根，但过滤允许子树外内容。
- 真实任务预算从 6 steps / 6 tool calls 提升到 10 / 10。

## 6. 已知限制

- 真实模型只完成一个任务；不能外推普遍能力。
- B0 是 Oracle 管线基线，不是智能策略。
- Mock B1/B2 使用固定动作。
- 成本必须配置价格，且当前无法表达峰谷和缓存价格。
- Provider 对 JSON、thinking、usage 和参数支持存在差异。
- V1 仍是本地同步 Harness，不含 V1.5 控制面。

## 7. 源码阅读顺序

1. `src/repairpilot/adapters/model/openai_compatible.py`
2. `src/repairpilot/composition.py`
3. `src/repairpilot/evaluation/models.py`
4. `src/repairpilot/evaluation/fixtures.py`
5. `src/repairpilot/evaluation/baselines.py`
6. `src/repairpilot/evaluation/runner.py`
7. `src/repairpilot/evaluation/cli.py`
8. `tests/integration/evaluation/test_mock_suite.py`
9. `tests/integration/evaluation/test_real_provider.py`

## 8. 手动失败实验

关闭 JSON Mode 或恢复默认 Thinking Mode 后运行真实模型测试：

```powershell
uv run pytest tests/integration/evaluation/test_real_provider.py -q -m integration
```

预期 4000 输出预算可能被 reasoning 消耗或 Action Parser 拒绝。启用：

```dotenv
REPAIRPILOT_MODEL_THINKING=disabled
REPAIRPILOT_MODEL_JSON_MODE=1
```

后应恢复稳定。
