# V1-09 Evaluation and V1 Release Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `superpowers:executing-plans`. Execute inline; spawn subagents only if the user explicitly authorizes it. Steps use checkbox syntax for tracking.

**Goal:** 接入通用 OpenAI-compatible Provider，建立 20 个修复任务和 B0/B1/B2 评测，生成可复现的 V1 报告并完成发布。

**Architecture:** Provider 是 `ModelProvider` 的 HTTP Adapter；评测器复用现有 Workspace、Docker Sandbox、Tool Registry 和 AgentLoop。Fixture 与报告版本化，Mock 评测离线确定性运行，真实模型评测显式启用。

**Tech Stack:** Python 3.14、httpx、Pydantic 2、FastAPI、Typer、Docker、pytest、Ruff、ty、Pyright、import-linter。

**Spec:** `docs/superpowers/specs/2026-11-28-v1-09-evaluation-and-release-design.md`

## Global Constraints

- 使用 `uv run` 和项目 `.venv`；禁止全局 Python、`pip` 或未批准的新依赖。
- 不改 `main`、不 push，不使用 `reset --hard`、`checkout --` 或 `--force`。
- Domain/Runtime 不得依赖 FastAPI、SQLAlchemy、SQLModel、Docker 或 httpx。
- 真实 Provider 使用通用 OpenAI-compatible 配置，不绑定供应商。
- API Key 只从环境读取，不进入日志、Event、报告、异常或命令输出。
- 普通 Unit/Contract/Component CI 不调用真实模型或 Docker。
- Docker、PostgreSQL、真实模型验收必须使用真实服务，不用纯 Fake 替代。
- 每个任务执行“失败测试 -> 确认原因 -> 最小实现 -> 通过 -> 独立提交”。
- 不实现 V1.5 审批、SSE、控制台、后台任务，也不进入 V2/V3。

---

### Task 1: Provider 配置与 OpenAI-compatible Adapter

**Files:**
- Modify: `src/repairpilot/config/settings.py`
- Create: `src/repairpilot/adapters/model/openai_compatible.py`
- Modify: `.env.example`
- Test: `tests/unit/config/test_settings.py`
- Create: `tests/contract/model/test_openai_compatible.py`

**Interfaces:**

```python
class Settings(BaseSettings):
    model_base_url: str | None = None
    model_api_key: SecretStr | None = None
    model_name: str | None = None
    model_temperature: float = Field(default=0.0, ge=0, le=2)
    model_timeout_seconds: float = Field(default=60.0, gt=0)
    model_input_cost_per_million_usd: Decimal | None = None
    model_output_cost_per_million_usd: Decimal | None = None
    run_real_model_tests: bool = False


class OpenAICompatibleProvider:
    name: str
    model: str

    async def generate(self, request: ModelRequest) -> ModelResponse: ...
```

- [ ] **Step 1: 写失败测试**

```python
def test_request_maps_messages_tokens_and_temperature() -> None:
    response = asyncio.run(provider.generate(request()))
    assert captured["url"] == "https://model.example/v1/chat/completions"
    assert captured["json"]["temperature"] == 0.0
    assert response.output_tokens == 12
```

另测 usage 缺失、非 2xx、非法 JSON、Markdown 文本和 API Key 不出现在异常/repr。

- [ ] **Step 2: 确认失败**

Run: `uv run pytest tests/unit/config/test_settings.py tests/contract/model/test_openai_compatible.py -q`

Expected: FAIL，因为配置和 Adapter 不存在。

- [ ] **Step 3: 最小实现**

构造 `/chat/completions` 请求，读取首条 message 与 usage；按可选单价计算成本。
异常只包含状态码和稳定分类，不包含 Prompt、响应正文或认证头。

- [ ] **Step 4: 验证**

Run: `uv run pytest tests/unit/config/test_settings.py tests/contract/model -q`

Expected: PASS；HTTP 仅使用 `httpx.MockTransport`。

- [ ] **Step 5: 提交**

`feat(provider): 接入通用 OpenAI-compatible 模型`

---

### Task 2: Provider Profile 装配与 API/CLI 可用性

**Files:**
- Modify: `src/repairpilot/composition.py`
- Modify: `src/repairpilot/api/app.py`
- Modify: `src/repairpilot/cli/main.py`
- Modify: `tests/component/test_composition.py`
- Modify: `tests/unit/cli/test_run_commands.py`
- Modify: `tests/contract/api/test_runs_api.py`

**Interfaces:**

```python
def configured_provider_profiles(settings: Settings) -> frozenset[str]: ...


def provider_for_profile(settings: Settings, profile: str) -> ModelProvider: ...
```

- [ ] **Step 1: 写失败测试**

无模型配置时只注册 `mock`；完整配置时注册
`{"mock", "openai-compatible"}`；不完整配置时启动失败且不回显 Key。API/CLI 选择未知
Profile 仍返回 `VALIDATION_ERROR`。

- [ ] **Step 2: 确认失败**

Run: `uv run pytest tests/component/test_composition.py tests/contract/api/test_runs_api.py -q`

Expected: FAIL，因为 Provider Profile 尚未接入 Composition。

- [ ] **Step 3: 最小实现**

Composition 使用 `provider_for_profile`；`create_api_app` 传递实际 Profile 集合；CLI
继续通过相同 Profile 名称选择 Provider。Mock 默认保持空脚本，真实 Profile 由配置启用。

- [ ] **Step 4: 验证**

Run: `uv run pytest tests/component/test_composition.py tests/contract/api/test_runs_api.py tests/unit/cli/test_run_commands.py -q`

- [ ] **Step 5: 提交**

`feat(composition): 按可信配置启用模型 Profile`

---

### Task 3: 自动 Patch Artifact 与完成关联

**Files:**
- Modify: `src/repairpilot/runtime/tools/schemas.py`
- Modify: `src/repairpilot/adapters/tools/git.py`
- Modify: `src/repairpilot/composition.py`
- Modify: `src/repairpilot/runtime/loop.py`
- Test: `tests/unit/adapters/tools/test_git.py`
- Test: `tests/component/runtime/test_agent_loop_success.py`
- Test: `tests/integration/api/test_run_api.py`

**Interfaces:**

```python
class ApplyPatchResult(ToolResultBase):
    artifact_id: UUID | None = None


class WorkspaceGitHandlers:
    def __init__(
        self,
        handles: WorkspaceHandleStore,
        artifacts: ArtifactStore | None = None,
    ) -> None: ...
```

- [ ] **Step 1: 写失败测试**

成功 Patch 后断言 Observation 有 Artifact ID；Run 完成 Outcome 和 `RUN_COMPLETED`
指向同一 `PATCH` Artifact，下载内容等于应用过的 Unified Diff。Artifact failure 映射为
Tool 失败。

- [ ] **Step 2: 确认失败**

Run: `uv run pytest tests/unit/adapters/tools/test_git.py tests/component/runtime/test_agent_loop_success.py -q`

Expected: FAIL，因为 Patch Artifact 尚未写入。

- [ ] **Step 3: 最小实现**

Handler 在 `git apply` 成功后写 `ArtifactKind.PATCH`；Loop 从最新成功的 Patch Observation
取得 Artifact ID并放入 Run Outcome。

- [ ] **Step 4: 验证**

Run: `uv run pytest tests/unit/adapters/tools/test_git.py tests/component/runtime/test_agent_loop_success.py -q`

Run: `uv run pytest tests/integration/api/test_run_api.py -q -m integration`

- [ ] **Step 5: 提交**

`feat(evaluation): 持久化可下载 Patch Artifact`

---

### Task 4: Evaluation 数据模型、Loader 与 Fixture Builder

**Files:**
- Create: `src/repairpilot/evaluation/__init__.py`
- Create: `src/repairpilot/evaluation/models.py`
- Create: `src/repairpilot/evaluation/loader.py`
- Create: `src/repairpilot/evaluation/fixtures.py`
- Test: `tests/unit/evaluation/test_loader.py`
- Test: `tests/component/evaluation/test_fixture_builder.py`

**Interfaces:**

```python
class EvaluationTask(DomainModel):
    id: str
    category: str
    task: str
    test_command: tuple[str, ...]
    allowed_paths: tuple[str, ...]
    budget: RunBudget
    mock_actions: tuple[AgentAction, ...]
    single_prompt_action: AgentAction


def load_suite(root: Path) -> tuple[EvaluationTask, ...]: ...


@dataclass(frozen=True, slots=True)
class PreparedFixture:
    task: EvaluationTask
    source: Path
    base_commit: str
    reference_patch: Path


def prepare_fixture(task_dir: Path, destination: Path) -> PreparedFixture: ...
```

- [ ] **Step 1: 写失败测试**

覆盖重复 ID、字段缺失、非法命令/路径、空动作、reference Patch 缺失；Builder 必须用
文件快照创建独立 Git Commit，且 reference Patch 不进入仓库。

- [ ] **Step 2: 确认失败**

Run: `uv run pytest tests/unit/evaluation/test_loader.py tests/component/evaluation/test_fixture_builder.py -q`

Expected: FAIL，因为 Evaluation 包不存在。

- [ ] **Step 3: 最小实现**

实现严格 Manifest 校验、稳定排序、隔离临时 Git 仓库和完整 Commit 读取。禁止绝对路径、
父目录和重复任务 ID。

- [ ] **Step 4: 验证**

Run: `uv run pytest tests/unit/evaluation/test_loader.py tests/component/evaluation/test_fixture_builder.py -q`

- [ ] **Step 5: 提交**

`feat(evaluation): 增加任务模型与隔离 Fixture Builder`

---

### Task 5: 20 个确定性修复任务

**Files:** 为下方 20 个任务 ID 各创建一个目录，每个目录包含 `task.json`、
`reference.patch` 和 `repo/**`。
- Test: `tests/contract/evaluation/test_suite_v1.py`

任务 ID 固定为：

```text
null-guard
off-by-one
missing-return
exception-fallback
empty-input
dict-default
string-normalization
date-boundary
validation-contract
pagination-limit
api-status-code
api-json-shape
parse-integer
transform-records
stable-dedup
decimal-rounding
retry-boundary
refactor-behavior
multi-file-dependency
regression-existing-test
```

- [ ] **Step 1: 写失败契约测试**

断言 Suite 恰好 20 个唯一任务，覆盖要求的六类问题；每个 Manifest 通过 Loader；
reference Patch 只修改 allowed paths，且 Mock 动作结构合法。

- [ ] **Step 2: 确认失败**

Run: `uv run pytest tests/contract/evaluation/test_suite_v1.py -q`

Expected: FAIL，因为任务目录不存在。

- [ ] **Step 3: 创建 Fixtures**

每个 `repo/` 是小型 Python/pytest 项目；初始测试失败。`reference.patch` 修复问题。
`mock_actions` 包含检查、Patch、测试和 Finish；`single_prompt_action` 只含一个 Patch。

- [ ] **Step 4: 验证**

Run: `uv run pytest tests/contract/evaluation/test_suite_v1.py -q`

Expected: PASS；精确 20 个任务，无重复 ID 或越界路径。

- [ ] **Step 5: 提交**

`test(evaluation): 增加 20 个确定性修复任务`

---

### Task 6: B0 Fixed Oracle 与 B1 Single Prompt

**Files:**
- Create: `src/repairpilot/evaluation/baselines.py`
- Create: `tests/component/evaluation/test_b0_b1.py`

**Interfaces:**

```python
@dataclass(frozen=True, slots=True)
class BaselineResult:
    task_id: str
    baseline: Literal["b0", "b1"]
    status: RunStatus
    tests_passed: bool
    patch_applied: bool
    changed_files_correct: bool
    failure_category: str | None
    patch_artifact_id: UUID | None
    model_calls: int
    tool_calls: int
    input_tokens: int
    output_tokens: int
    cost_usd: Decimal | None
    duration_ms: int
    oracle: bool


async def run_b0(fixture: PreparedFixture, sandbox: SandboxProvider) -> BaselineResult: ...
async def run_b1(
    fixture: PreparedFixture,
    provider: ModelProvider,
    sandbox: SandboxProvider,
) -> BaselineResult: ...
```

- [ ] **Step 1: 写失败测试**

B0 必须应用 reference Patch、跑测试并标记 `oracle=true`；B1 只调用 Provider 一次，
解析 `TOOL_CALL apply_patch`，应用后测试，不产生第二次模型调用。

- [ ] **Step 2: 确认失败**

Run: `uv run pytest tests/component/evaluation/test_b0_b1.py -q`

Expected: FAIL，因为 Baseline 执行器不存在。

- [ ] **Step 3: 最小实现**

B0/B1 共用 Workspace/路径/Patch/测试与结果映射；B0 不调用 Provider；B1 不进入 AgentLoop。

- [ ] **Step 4: 验证**

Run: `uv run pytest tests/component/evaluation/test_b0_b1.py -q`

- [ ] **Step 5: 提交**

`feat(evaluation): 实现 B0 与 B1 基线`

---

### Task 7: B2 Loop、Runner 与 JSON/Markdown 报告

**Files:**
- Create: `src/repairpilot/evaluation/runner.py`
- Create: `src/repairpilot/evaluation/reporting.py`
- Create: `tests/component/evaluation/test_runner.py`
- Create: `tests/contract/evaluation/test_report_schema.py`

**Interfaces:**

```python
@dataclass(frozen=True, slots=True)
class EvaluationRun:
    suite: str
    baseline: Literal["b0", "b1", "b2"]
    provider_profile: str
    provider_name: str
    model_name: str
    temperature: float
    results: tuple[BaselineResult, ...]


class EvaluationRunner:
    async def run(
        self,
        tasks: tuple[EvaluationTask, ...],
        baselines: tuple[Literal["b0", "b1", "b2"], ...],
        *,
        provider_profile: str,
    ) -> EvaluationRun: ...


def write_reports(run: EvaluationRun, output_dir: Path) -> tuple[Path, Path]: ...
```

- [ ] **Step 1: 写失败测试**

Mock B2 使用 task `mock_actions` 和真实 Workspace/Sandbox 抽象；结果包含逐任务状态、
模型/工具调用、Token、成本和失败分类。JSON 可重新校验；Markdown 汇总 B0/B1/B2；
报告中不得出现 API Key、Prompt 正文或宿主路径。

- [ ] **Step 2: 确认失败**

Run: `uv run pytest tests/component/evaluation/test_runner.py tests/contract/evaluation/test_report_schema.py -q`

Expected: FAIL，因为 Runner/Reporter 不存在。

- [ ] **Step 3: 最小实现**

B2 构造现有 AgentLoop、Tool Registry 和确定性 Mock；Runner 统一执行三种 Baseline并
统计。报告使用固定失败分类，原子写入 JSON 与 Markdown。

- [ ] **Step 4: 验证**

Run: `uv run pytest tests/component/evaluation/test_runner.py tests/contract/evaluation/test_report_schema.py -q`

- [ ] **Step 5: 提交**

`feat(evaluation): 运行 B2 并生成可审计报告`

---

### Task 8: `repairpilot eval` 与全量 Docker Mock 套件

**Files:**
- Create: `src/repairpilot/cli/evaluation.py`
- Modify: `src/repairpilot/cli/main.py`
- Create: `tests/unit/cli/test_eval_command.py`
- Create: `tests/integration/evaluation/test_mock_suite.py`

**Interfaces:**

```text
repairpilot eval
  --suite v1
  --baseline b0|b1|b2   # repeatable; default b0,b1,b2
  --provider-profile mock|openai-compatible
  --task TASK_ID        # repeatable; default all 20
  --output-dir PATH
```

- [ ] **Step 1: 写失败测试**

CLI 将参数映射到 `EvaluationRunner`；默认输出目录与退出码正确。真实 Profile 在未设置
`REPAIRPILOT_RUN_REAL_MODEL_TESTS=1` 时拒绝执行。

- [ ] **Step 2: 确认失败**

Run: `uv run pytest tests/unit/cli/test_eval_command.py -q`

Expected: FAIL，因为 `eval` 命令不存在。

- [ ] **Step 3: 最小实现**

注册 CLI 命令并通过 Composition 获取 Provider；Mock 全量运行 20 个任务、三组基线，
使用真实 Docker Sandbox。默认写入 `evaluation/reports/`。

- [ ] **Step 4: 验证真实 Docker**

Run: `uv run repairpilot eval --suite v1 --provider-profile mock`

Run: `uv run pytest tests/integration/evaluation/test_mock_suite.py -q -m integration`

Expected: PASS；20 个任务的 B0/B1/B2 均有结果，B0 全部通过，报告可重新解析。

- [ ] **Step 5: 提交**

`feat(evaluation): 增加全量 Mock 评测命令`

---

### Task 9: 真实模型至少一个任务验收

**Files:**
- Create: `tests/integration/evaluation/test_real_provider.py`
- Create: `evaluation/reports/v1-real-model.md`
- Create: `evaluation/reports/v1-real-model.json`

- [ ] **Step 1: 写门禁测试**

未设置 `REPAIRPILOT_RUN_REAL_MODEL_TESTS=1` 或模型三项必填配置时 skip，并给出缺失项
名称，不输出值。启用后通过真实 Provider 运行指定任务，记录模型、温度、Token、成本或
`null` 成本、延迟和失败分类。

- [ ] **Step 2: 确认本地配置**

只检查配置是否存在，不输出 Base URL、Key、完整环境变量或 Prompt。

- [ ] **Step 3: 运行真实任务**

Run: `$env:REPAIRPILOT_RUN_REAL_MODEL_TESTS='1'; uv run repairpilot eval --suite v1 --task null-guard --baseline b2 --provider-profile openai-compatible`

Expected: 至少一个任务返回可验证终态；修复成功或失败都必须如实生成报告。

- [ ] **Step 4: 验证**

Run: `$env:REPAIRPILOT_RUN_REAL_MODEL_TESTS='1'; uv run pytest tests/integration/evaluation/test_real_provider.py -q -m integration`

Expected: PASS。如果外部 Provider 不可用，停止阶段并报告外部阻塞，不伪造结果。

- [ ] **Step 5: 提交**

`test(evaluation): 完成真实模型端到端验收`

---

### Task 10: V1 发布文档、完整门禁与标签

**Files:**
- Create: `docs/evaluation/v1-release-report.md`
- Create: `evaluation/reports/v1-mock.json`
- Create: `evaluation/reports/v1-mock.md`
- Create: `docs/stages/v1-09-evaluation-and-release.md`
- Modify: `README.md`
- Modify: `docs/README.md`
- Modify: `docs/engineering/{architecture,agent-protocol,progress,roadmap,testing-and-evaluation,tools-and-sandbox}.md`
- Modify: `docs/versions/v1/{requirements,domain-model,api-design}.md`

- [ ] **Step 1: 汇总发布事实**

写实际 Mock/真实模型结果、逐任务表、B0/B1/B2 对比、模型与参数、Token/成本、失败案例、
已知限制和不声称生产可用声明。将最终 Mock JSON/Markdown 复制为稳定的
`evaluation/reports/v1-mock.*`；时间戳版本保留为原始运行记录。

- [ ] **Step 2: 运行完整门禁**

```powershell
docker build -t repairpilot-sandbox:py314-v1 docker/sandbox
docker compose up -d postgres
$env:REPAIRPILOT_DATABASE_URL = "postgresql+asyncpg://repairpilot:repairpilot@127.0.0.1:5433/repairpilot_test"
uv run alembic upgrade head
uv run alembic check
uv run ruff format --check .
uv run ruff check .
uv run ty check --python .venv --project . src
uv run pyright
uv run lint-imports
uv run pytest tests/unit tests/contract tests/component -q
uv run pytest tests/integration -q -m integration
uv run repairpilot eval --suite v1 --provider-profile mock
git diff --check
```

- [ ] **Step 3: 范围自检**

确认完成 FR-02、FR-12 和 V1 发布标准；没有把 B0 Oracle 当作智能能力，没有声称生产
质量或普遍可靠性。

- [ ] **Step 4: 提交、打标签并停止**

```powershell
git add README.md docs evaluation
git commit -m "docs(v1-09): 完成 V1 评测与发布"
git tag v1.09-v1-release
git status --short
```

Expected: 工作树干净，标签指向阶段最终提交；不进入 V1.5。
