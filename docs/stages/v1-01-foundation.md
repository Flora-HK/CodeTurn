# V1-01 工程骨架与质量门禁阶段报告

> 完成日期：2026-11-26
> 当前分支：`task/root/2026-11-25-repairpilot-bootstrap`
> 最终提交：标签 `v1.01-foundation` 指向的提交
> 报告生成前代码基线：`126b80b`

## 1. 阶段结果

V1-01 已建立可安装、可运行、可测试、可类型检查的最小 Python 工程骨架。
阶段只包含配置、FastAPI 应用工厂、存活检查、请求 ID、日志脱敏、CLI、质量门禁和
CI，不包含任何修复 Agent 能力。

建议用以下命令确认最终标签对应的完整 SHA：

```powershell
git rev-parse v1.01-foundation
```

## 2. 提交历史

| Commit | 内容 |
|---|---|
| `aedc757` | Python 3.14 可安装工程骨架与依赖锁定 |
| `7e6c5b9` | 强类型配置及生产/非回环 Token 校验 |
| `1dc3178` | FastAPI 应用工厂与 `/api/v1/health/live` |
| `5ab3ec2` | 请求 ID、JSON 日志格式与敏感头脱敏 |
| `bbff0ac` | `version`、`--version` 与安全 `doctor` 命令 |
| `126b80b` | Ruff、ty、Pyright、import-linter 和 pytest 门禁 |

## 3. 修改文件

- 工程元数据：`pyproject.toml`、`uv.lock`、`.python-version`、`.env.example`
- 应用代码：`src/repairpilot/**`
- 测试：`tests/unit/**`、`tests/contract/api/**`
- 质量配置：`pyrightconfig.json`、`pyproject.toml`、`.github/workflows/ci.yml`
- 文档：`README.md`、`docs/engineering/progress.md`、本报告
- 计划格式同步：`docs/superpowers/plans/2026-11-25-v1-01-foundation.md`

## 4. 实际验证

每个任务均按 TDD 先运行对应测试并确认因缺失实现而失败，再写最小实现并运行通过。

| 命令 | 实际结果 |
|---|---|
| `uv sync --all-groups` | 成功，解析 74 个包，检查 72 个包 |
| `uv run ruff format --check .` | 通过 |
| `uv run ruff check .` | 通过 |
| `uv run ty check --python .venv --project . src` | 通过 |
| `uv run pyright` | `0 errors, 0 warnings, 0 informations` |
| `uv run lint-imports` | 2 个契约全部 KEPT |
| `uv run pytest tests/unit tests/contract -q` | `15 passed` |
| `git diff --check` | 通过 |

手工运行结果：

```text
uv run repairpilot version        -> 0.1.0
uv run repairpilot --version      -> 0.1.0
uv run repairpilot doctor         -> environment=development
                                     host=127.0.0.1
                                     api_token=not-configured
GET /api/v1/health/live           -> 200 {"status":"ok"}
```

## 5. 已知局限

- 没有 Domain、Agent Loop、Action、Tool Registry、Workspace 或修复能力。
- 没有数据库、Docker、Run API、认证、取消或恢复能力。
- 健康检查只有 `live`，没有依赖数据库的 `ready`。
- JSON 日志格式和脱敏函数已建立，但请求生命周期日志尚未接入。
- CI 文件已完成静态校验，但本次本地开发没有实际触发 GitHub Actions。

## 6. 与计划的偏差

- 按用户确认，版本入口同时支持 `repairpilot version` 和
  `repairpilot --version`。
- 按用户确认，健康检查采用 `/api/v1/health/live`。
- 为覆盖安全边界，额外测试非回环 Token 校验、请求 ID 保留、Cookie/API Key
  脱敏、JSON 格式和 `doctor` Token 不泄露。
- import-linter 检查外部禁止模块时增加了
  `include_external_packages = true`，这是工具配置要求。
- Ruff 格式化了原实施计划中的 Python 示例，未改变计划语义。

## 7. 源码阅读顺序

1. `src/repairpilot/__init__.py`
2. `src/repairpilot/config/settings.py`
3. `src/repairpilot/api/app.py`
4. `src/repairpilot/api/routes/health.py`
5. `src/repairpilot/api/middleware.py`
6. `src/repairpilot/observability/logging.py`
7. `src/repairpilot/cli/main.py`
8. `tests/unit` 与 `tests/contract`

## 8. 源码理解问题

1. 为什么 `create_app()` 接受 `Settings` 参数，而不是在模块导入时直接创建全局应用？
2. `Settings.validate_security()` 分别保护了哪两种启动配置风险？
3. `request_id_middleware()` 在请求头合法和非法时分别如何得到 `request_id`？
4. import-linter 的两个契约分别阻止哪种依赖，为什么这比只靠代码审查更可靠？
5. `doctor` 为什么只输出 Token 的配置状态，而不能输出 Token 或其长度？

## 9. 手动失败实验

在 `src/repairpilot/domain/__init__.py` 临时增加：

```python
import fastapi
```

然后运行：

```powershell
uv run pytest tests/unit/architecture/test_layer_packages.py -q
uv run lint-imports
```

预期两项检查都失败，分别报告 domain 出现基础设施导入和契约被破坏。完成后删除该
临时导入并重新运行两条命令，确认恢复通过。
