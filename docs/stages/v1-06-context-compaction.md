# V1-06 Context Compaction 阶段报告

> 完成日期：2026-11-27
> 当前分支：`task/root/2026-11-25-repairpilot-bootstrap`
> 阶段设计：`docs/superpowers/specs/2026-11-27-v1-06-context-compaction-design.md`
> 实施计划：`docs/superpowers/plans/2026-11-27-v1-06-context-compaction.md`
> 完成标记：`v1.06-context-compaction`

## 1. 阶段结果

V1-06 已在 Agent Loop 中加入确定性的输入 Token 估算、触发策略、结构化摘要、
摘要 Artifact 和显式压缩 Event：

```text
Context Candidate
-> deterministic token estimate
-> policy decision
-> CONTEXT_COMPACTION_STARTED
-> deterministic structured summary
-> summary Artifact
-> CONTEXT_COMPACTED
-> rebuilt Context
```

本阶段没有调用模型生成摘要，没有读取 `.env` 或 DeepSeek Key，也没有增加模型调用、
网络请求或外部 tokenizer 依赖。

## 2. 主要提交

| Commit | 内容 |
|---|---|
| `57bb1f3` | 压缩运行时契约与稳定错误 |
| `8dbc930` | 确定性 Token Estimator |
| `c975590` | 四类压缩触发策略 |
| `ddaec5d` | 结构化摘要与失败摘录脱敏 |
| `2a26e82` | ContextBuilder 使用摘要和工具记录 |
| `470a811` | 摘要 Artifact Writer |
| `6c9f357` | Loop 压缩编排、Event 和预算门禁 |
| `b1e34cc` | 恢复信息与现有 Docker 回归 |

## 3. 实现结构

```text
src/repairpilot/runtime/
├── context_models.py       # 运行时压缩契约
├── token_estimator.py      # 保守字符级 Token 估算
├── context_policy.py       # 四类触发条件
├── context_compactor.py    # 稳定 JSON 摘要
├── context_builder.py      # 摘要 + 最近工具记录
└── loop.py                 # 压缩、Artifact、Event、预算

src/repairpilot/adapters/artifacts/summary.py
└── LocalArtifactWriter -> SummaryWriter

src/repairpilot/observability/redaction.py
└── 摘要和失败输出的敏感信息/宿主路径脱敏
```

## 4. 实际行为

### 4.1 Token 估算

- ASCII 每 4 字符约 1 Token，向上取整。
- 非 ASCII 每字符 1 Token。
- 每条 Message 固定增加 4 Token 开销。
- 模型实际返回的 `input_tokens` 仍累计到现有预算并受 StopPolicy 限制。

### 4.2 触发条件

- 输入估算达到剩余输入预算的 80%。
- Observation 累计估算达到剩余输入预算的 40%。
- 最近连续 3 条 Observation 相同。
- 旧记录超过最近保留数量且达到最小可压缩记录数。

### 4.3 摘要与恢复信息

摘要包含：

- 任务、仓库、测试命令、Run 状态和预算。
- Tool Call ID、工具名、参数摘要和状态。
- 最后测试 exit code、通过/失败数量、Artifact ID 和受控失败断言摘录。
- Patch 修改文件、Patch SHA-256。
- DENY/FAILED 错误与下一步提示。
- 上一版摘要（受总长度限制）。

摘要不复制未声明的 `structured_data` 字段，不包含完整输出、Prompt、环境变量、
API Key 或宿主绝对路径。摘要长度上限默认 8,000 字符，并始终缩减为合法 JSON。

### 4.4 Event 与失败

```text
CONTEXT_COMPACTION_STARTED
CONTEXT_COMPACTED
```

两个 Event 进入现有连续 EventJournal。摘要 Writer 缺失或失败会以
`CONTEXT_COMPACTION_FAILED` 结束，且不调用下一次 Provider。压缩后仍超输入预算会以
`BUDGET_EXHAUSTED` 在 Provider 调用前结束。

## 5. 实际验证

| 命令 | 实际结果 |
|---|---|
| `uv sync --all-groups` | 通过 |
| `uv run ruff format --check .` | 通过 |
| `uv run ruff check .` | 通过 |
| `uv run ty check --python .venv --project . src` | 通过 |
| `uv run pyright` | `0 errors, 0 warnings, 0 informations` |
| `uv run lint-imports` | 5 个契约全部 KEPT |
| `uv run pytest tests/unit tests/contract tests/component -q` | `225 passed, 1 skipped` |
| `uv run pytest tests/integration -q -m integration` | `1 passed` |
| `git diff --check` | 通过 |

符号链接测试仍因当前 Windows 用户权限跳过；Linux CI 会实际执行。

## 6. 与计划偏差

- 测试 Fixture 最初把 `ContextCompactionConfig` 直接传给 Policy 参数；已改为显式
  `ContextCompactionPolicy`，生产接口保持清晰。
- 压缩后预算测试使用真实请求估算边界调整预算数值，没有放宽生产检查。
- 失败断言摘录使用现有 `RunTestsResult.summary` 字段，没有新增公共 Schema 字段。

## 7. 已知限制

- Token 估算是供应商无关的保守近似，不保证与 DeepSeek tokenizer 完全一致。
- 摘要只保留结构化事实，不能推断未显式记录的隐含用户计划。
- 摘要 Artifact 仍由本地临时 Writer 保存，跨进程恢复和持久化元数据属于 V1-07。
- 压缩不会调用 DeepSeek；真实模型 Provider 接入仍属于后续阶段。

## 8. 源码阅读顺序

1. `src/repairpilot/runtime/context_models.py`
2. `src/repairpilot/runtime/token_estimator.py`
3. `src/repairpilot/runtime/context_policy.py`
4. `src/repairpilot/runtime/context_compactor.py`
5. `src/repairpilot/runtime/context_builder.py`
6. `src/repairpilot/runtime/loop.py`
7. `src/repairpilot/adapters/artifacts/summary.py`
8. `tests/component/runtime/test_context_compaction_loop.py`
9. `tests/component/runtime/test_context_recovery.py`

## 9. 手动失败实验

移除 `ContextBuilder` 中的 Summary 区块后运行：

```powershell
uv run pytest tests/component/runtime/test_context_recovery.py -q
```

预期恢复信息测试失败；恢复 Summary 后应通过。

移除 Loop 的压缩后预算检查后运行：

```powershell
uv run pytest tests/component/runtime/test_context_compaction_loop.py -q
```

预期“压缩后仍超预算”测试失败；恢复检查后应通过。
