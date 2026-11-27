# RepairPilot V1-03 Mock Agent Loop Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 实现可离线、确定性运行的单 Run Agent Loop，完成 Mock Model、严格 Action 解析、
Mock Tool、Observation 回填、预算与停止策略、审批暂停和完成验证。

**Architecture:** Runtime 通过现有 `ModelProvider` 与 `EventStore` Port 工作；工具执行、
完成验证、时钟和 ID 使用注入函数。Loop 串行追加事件，Context 只做最小非压缩构造，
不实现 Tool Registry、真实 Sandbox、数据库或 Context Compaction。

**Tech Stack:** Python 3.14、Pydantic 2、pytest、Ruff、ty、Pyright、
import-linter、uv。

**Spec:**

- `docs/superpowers/specs/2026-11-27-v1-03-mock-agent-loop-design.md`
- `docs/versions/v1/requirements.md`
- `docs/engineering/agent-protocol.md`
- `docs/engineering/architecture.md`
- `docs/engineering/testing-and-evaluation.md`

## Global Constraints

- 只实现 V1-03，不提前实现 Tool Registry、Workspace/Sandbox、Compaction、数据库或 API。
- 使用 `E:\Projects\repairpilot\.venv`，所有 Python 命令通过 `uv run`。
- Runtime 只依赖 Domain、Ports 和标准库，不导入 Adapter、API、Application 或基础设施。
- 模型输出先解析为 Action，再执行；禁止自由文本控制流。
- 非法 Action 不重试，直接以稳定错误结束。
- `FINISH` 不通过 `CompletionValidator` 时不能产生 `COMPLETED`。
- `REQUEST_APPROVAL` 只能停在 `WAITING_APPROVAL`，不得自动批准。
- Event 必须连续追加，ID 和时间全部可注入。
- 每个任务先写失败测试并确认失败原因，再写最小实现。
- 每完成一个可独立验收任务提交一次，提交信息必须说明新增能力。
- 不复制第三方源代码，不启动子代理；沿用当前 inline 执行要求。
- 不直接修改 `main`，不 push，不使用 `reset --hard`。

## File Map

### Runtime

- `src/repairpilot/runtime/action_parser.py`：严格 Action JSON 解析。
- `src/repairpilot/runtime/context_builder.py`：最小、有界、非压缩上下文。
- `src/repairpilot/runtime/event_journal.py`：Event ID、时间、序号与追加。
- `src/repairpilot/runtime/stop_policy.py`：统一停止判定。
- `src/repairpilot/runtime/tooling.py`：内部工具执行与完成验证结果。
- `src/repairpilot/runtime/loop.py`：单 Run 执行编排。

### Adapter

- `src/repairpilot/adapters/model/mock.py`：Scripted Mock Provider。

### Tests

- `tests/support/factories.py`：共享的确定性 Run/Event 测试工厂。
- `tests/unit/runtime/**`
- `tests/unit/adapters/model/**`
- `tests/component/runtime/**`
- `tests/contract/schemas/event.schema.json`
- `.github/workflows/ci.yml`

---

### Task 1: 扩展 Loop 错误码与预算检查助手

**Files:**

- Modify: `src/repairpilot/domain/errors.py`
- Modify: `src/repairpilot/domain/budgets.py`
- Modify: `tests/unit/domain/test_errors.py`
- Modify: `tests/unit/domain/test_budgets.py`
- Modify: `tests/contract/schemas/event.schema.json`

**Interfaces:**

- Produces: `ErrorCode.ACTION_INVALID`
- Produces: `ErrorCode.MODEL_ERROR`
- Produces: `ErrorCode.TOOL_EXECUTION_FAILED`
- Produces: `ErrorCode.NO_PROGRESS`
- Produces: `ErrorCode.COMPLETION_UNVERIFIED`
- Produces: `ErrorCode.INTERNAL_ERROR`
- Produces: `add_budget_usage(usage, delta) -> BudgetUsage`
- Produces: `ensure_budget_available(budget, usage) -> None`
- Preserves: `consume_budget(budget, usage, delta) -> BudgetUsage`

- [ ] **Step 1: 增加错误码与预算助手失败测试**

在 `tests/unit/domain/test_errors.py` 增加：

```python
def test_runtime_error_codes_are_stable() -> None:
    assert {code.value for code in ErrorCode} >= {
        "ACTION_INVALID",
        "MODEL_ERROR",
        "TOOL_EXECUTION_FAILED",
        "NO_PROGRESS",
        "COMPLETION_UNVERIFIED",
        "INTERNAL_ERROR",
    }
```

在 `tests/unit/domain/test_budgets.py` 增加：

```python
from repairpilot.domain.budgets import add_budget_usage, ensure_budget_available


def test_budget_helpers_separate_accumulation_from_checking() -> None:
    updated = add_budget_usage(
        BudgetUsage(),
        BudgetDelta(output_tokens=500),
    )
    assert updated.output_tokens == 500

    with pytest.raises(BudgetExhausted):
        ensure_budget_available(make_budget(), updated)
```

- [ ] **Step 2: 运行并确认失败**

```powershell
uv run pytest tests/unit/domain/test_errors.py tests/unit/domain/test_budgets.py -q
```

Expected: FAIL，新错误码和预算助手尚不存在。

- [ ] **Step 3: 扩展错误码并重构预算助手**

在 `ErrorCode` 中追加：

```python
    ACTION_INVALID = "ACTION_INVALID"
    MODEL_ERROR = "MODEL_ERROR"
    TOOL_EXECUTION_FAILED = "TOOL_EXECUTION_FAILED"
    NO_PROGRESS = "NO_PROGRESS"
    COMPLETION_UNVERIFIED = "COMPLETION_UNVERIFIED"
    INTERNAL_ERROR = "INTERNAL_ERROR"
```

将 `consume_budget()` 中的累计和比较逻辑提取为：

```python
def add_budget_usage(usage: BudgetUsage, delta: BudgetDelta) -> BudgetUsage:
    return BudgetUsage(
        steps_completed=usage.steps_completed + delta.steps,
        tool_calls_completed=usage.tool_calls_completed + delta.tool_calls,
        input_tokens=usage.input_tokens + delta.input_tokens,
        output_tokens=usage.output_tokens + delta.output_tokens,
        cost_usd=usage.cost_usd + delta.cost_usd,
        elapsed_seconds=usage.elapsed_seconds + delta.elapsed_seconds,
    )


def ensure_budget_available(budget: RunBudget, usage: BudgetUsage) -> None:
    limits = (
        (usage.steps_completed, budget.max_steps, "max_steps"),
        (usage.tool_calls_completed, budget.max_tool_calls, "max_tool_calls"),
        (usage.input_tokens, budget.max_input_tokens, "max_input_tokens"),
        (usage.output_tokens, budget.max_output_tokens, "max_output_tokens"),
        (usage.cost_usd, budget.max_cost_usd, "max_cost_usd"),
        (usage.elapsed_seconds, budget.max_wall_time_seconds, "max_wall_time_seconds"),
    )
    for current, limit, name in limits:
        if current >= limit:
            raise BudgetExhausted(f"{name} reached")


def consume_budget(
    budget: RunBudget,
    usage: BudgetUsage,
    delta: BudgetDelta,
) -> BudgetUsage:
    updated = add_budget_usage(usage, delta)
    ensure_budget_available(budget, updated)
    return updated
```

- [ ] **Step 4: 更新 Event Schema 快照**

```powershell
uv run python -m tests.contract.update_schema_snapshots
uv run pytest tests/contract/test_schema_snapshots.py -q
```

Expected: Event Schema 快照包含新增 ErrorCode，测试通过。

- [ ] **Step 5: 运行局部门禁**

```powershell
uv run pytest tests/unit/domain/test_errors.py tests/unit/domain/test_budgets.py tests/contract/test_schema_snapshots.py -q
uv run ruff format --check src/repairpilot/domain tests/unit/domain tests/contract
uv run ruff check src/repairpilot/domain tests/unit/domain tests/contract
uv run ty check --python .venv --project . src/repairpilot/domain
uv run pyright src/repairpilot/domain tests/unit/domain tests/contract
```

Expected: 全部退出码为 0。

- [ ] **Step 6: 提交**

```powershell
git add src/repairpilot/domain tests/unit/domain tests/contract/schemas/event.schema.json
git commit -m "feat(runtime): 扩展循环错误码与预算检查助手"
```

---

### Task 2: 严格 ActionParser

**Files:**

- Create: `src/repairpilot/runtime/action_parser.py`
- Create: `tests/unit/runtime/test_action_parser.py`

**Interfaces:**

- Consumes: `ModelResponse`、`ActionAdapter`、`ErrorCode.ACTION_INVALID`
- Produces: `ActionParseError`
- Produces: `ActionParser.parse(response: ModelResponse) -> AgentAction`

- [ ] **Step 1: 写失败测试**

```python
# tests/unit/runtime/test_action_parser.py
import pytest

from repairpilot.domain.actions import FinishAction, ToolCallAction
from repairpilot.domain.errors import ErrorCode
from repairpilot.domain.model import ModelResponse
from repairpilot.runtime.action_parser import ActionParseError, ActionParser


def response(content: str) -> ModelResponse:
    return ModelResponse(content=content, input_tokens=1, output_tokens=1)


def test_parser_accepts_finish_action() -> None:
    action = ActionParser().parse(
        response(
            '{"type":"FINISH","schema_version":"agent-protocol-v1",'
            '"summary":"done","expected_status":"COMPLETED"}'
        )
    )
    assert isinstance(action, FinishAction)


def test_parser_accepts_tool_call_action() -> None:
    action = ActionParser().parse(
        response(
            '{"type":"TOOL_CALL","schema_version":"agent-protocol-v1",'
            '"tool_name":"read_file","arguments":{"path":"a.py"},'
            '"reason":"inspect"}'
        )
    )
    assert isinstance(action, ToolCallAction)


@pytest.mark.parametrize(
    "content",
    [
        "not json",
        "`" * 3 + 'json\n{"type":"FINISH"}\n' + "`" * 3,
        '{"type":"FINISH","extra":true}',
        "[]",
    ],
)
def test_parser_rejects_non_contract_output(content: str) -> None:
    with pytest.raises(ActionParseError) as caught:
        ActionParser().parse(response(content))
    assert caught.value.code is ErrorCode.ACTION_INVALID
```

- [ ] **Step 2: 运行并确认失败**

```powershell
uv run pytest tests/unit/runtime/test_action_parser.py -q
```

Expected: FAIL，`repairpilot.runtime.action_parser` 不存在。

- [ ] **Step 3: 实现 ActionParser**

```python
# src/repairpilot/runtime/action_parser.py
from pydantic import ValidationError

from repairpilot.domain.actions import ActionAdapter, AgentAction
from repairpilot.domain.errors import ErrorCode
from repairpilot.domain.model import ModelResponse


class ActionParseError(Exception):
    code = ErrorCode.ACTION_INVALID

    def __init__(self, message: str = "invalid action output") -> None:
        super().__init__(message)


class ActionParser:
    def parse(self, response: ModelResponse) -> AgentAction:
        try:
            return ActionAdapter.validate_json(response.content)
        except (ValidationError, ValueError) as exc:
            raise ActionParseError() from exc
```

- [ ] **Step 4: 运行测试与局部门禁**

```powershell
uv run pytest tests/unit/runtime/test_action_parser.py -q
uv run ruff format --check src/repairpilot/runtime tests/unit/runtime
uv run ruff check src/repairpilot/runtime tests/unit/runtime
uv run ty check --python .venv --project . src/repairpilot/runtime
uv run pyright src/repairpilot/runtime tests/unit/runtime
```

Expected: 全部退出码为 0。

- [ ] **Step 5: 提交**

```powershell
git add src/repairpilot/runtime/action_parser.py tests/unit/runtime/test_action_parser.py
git commit -m "feat(runtime): 增加严格 Action JSON 解析"
```

---

### Task 3: 最小 ContextBuilder 与测试工厂

**Files:**

- Create: `src/repairpilot/runtime/context_builder.py`
- Create: `tests/support/__init__.py`
- Create: `tests/support/factories.py`
- Create: `tests/unit/runtime/test_context_builder.py`

**Interfaces:**

- Consumes: `AgentRun`、`Observation`、`ModelRequest`
- Produces: `MAX_CONTEXT_OBSERVATIONS = 20`
- Produces: `MAX_CONTEXT_CHARACTERS = 24_000`
- Produces: `ContextBuilder.build(run, observations, *, remaining_output_tokens)`
- Produces test factory: `make_run(...) -> AgentRun`

- [ ] **Step 1: 创建共享 Run 工厂**

```python
# tests/support/factories.py
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from repairpilot.domain.budgets import RunBudget
from repairpilot.domain.enums import WorkspaceKind, WorkspaceState
from repairpilot.domain.run import AgentRun, RunSpec, new_run
from repairpilot.domain.workspace import WorkspaceRef

NOW = datetime(2026, 11, 27, 12, tzinfo=UTC)
RUN_ID = UUID("00000000-0000-4000-8000-000000000100")


def make_run(
    *,
    max_steps: int = 4,
    max_tool_calls: int = 4,
    max_input_tokens: int = 10_000,
    max_output_tokens: int = 2_000,
    max_cost_usd: Decimal = Decimal("1.00"),
    max_wall_time_seconds: int = 3_600,
    no_progress_limit: int = 2,
) -> AgentRun:
    return new_run(
        run_id=RUN_ID,
        spec=RunSpec(
            task="fix the failing null check",
            repo_ref="fixture-null-guard",
            base_commit="abc123",
            test_command=("pytest", "-q"),
            provider_profile="mock",
        ),
        budget=RunBudget(
            max_steps=max_steps,
            max_tool_calls=max_tool_calls,
            max_input_tokens=max_input_tokens,
            max_output_tokens=max_output_tokens,
            max_cost_usd=max_cost_usd,
            max_wall_time_seconds=max_wall_time_seconds,
            no_progress_limit=no_progress_limit,
        ),
        workspace_ref=WorkspaceRef(
            workspace_id=UUID("00000000-0000-4000-8000-000000000101"),
            kind=WorkspaceKind.DOCKER,
            state=WorkspaceState.READY,
            base_commit="abc123",
            created_at=NOW,
        ),
        created_at=NOW,
    )
```

```python
# tests/support/__init__.py
"""Shared deterministic test fixtures."""
```

- [ ] **Step 2: 写 ContextBuilder 失败测试**

```python
# tests/unit/runtime/test_context_builder.py
from repairpilot.domain.enums import MessageRole, ToolCallStatus
from repairpilot.domain.tooling import Observation
from repairpilot.runtime.context_builder import ContextBuilder
from tests.support.factories import make_run


def observation(index: int, summary: str | None = None) -> Observation:
    return Observation(
        status=ToolCallStatus.SUCCEEDED,
        summary=summary or f"result {index}",
        structured_data={"index": index},
    )


def test_context_is_stable_and_keeps_observation_order() -> None:
    request = ContextBuilder().build(
        make_run(),
        (observation(1), observation(2)),
        remaining_output_tokens=500,
    )
    assert request.messages[0].role is MessageRole.SYSTEM
    assert request.messages[1].role is MessageRole.USER
    assert request.messages[1].content.index("result 1") < request.messages[1].content.index(
        "result 2"
    )
    assert request.temperature == 0.0
    assert request.max_output_tokens == 500


def test_context_keeps_only_recent_observations() -> None:
    request = ContextBuilder().build(
        make_run(),
        tuple(observation(index) for index in range(25)),
        remaining_output_tokens=500,
    )
    content = request.messages[1].content
    assert "result 0" not in content
    assert "result 24" in content


def test_context_never_exceeds_character_budget() -> None:
    observations = tuple(observation(index, "x" * 8_000) for index in range(5))
    request = ContextBuilder().build(
        make_run(),
        observations,
        remaining_output_tokens=500,
    )
    total = sum(len(message.content) for message in request.messages)
    assert total <= 24_000
```

- [ ] **Step 3: 运行并确认失败**

```powershell
uv run pytest tests/unit/runtime/test_context_builder.py -q
```

Expected: FAIL，`repairpilot.runtime.context_builder` 不存在。

- [ ] **Step 4: 实现 ContextBuilder**

```python
# src/repairpilot/runtime/context_builder.py
import json

from repairpilot.domain.enums import MessageRole
from repairpilot.domain.model import ModelMessage, ModelRequest
from repairpilot.domain.run import AgentRun
from repairpilot.domain.tooling import Observation

MAX_CONTEXT_OBSERVATIONS = 20
MAX_CONTEXT_CHARACTERS = 24_000

SYSTEM_INSTRUCTION = (
    "Return exactly one JSON object matching the agent-protocol-v1 AgentAction "
    "contract. Do not return Markdown, prose, or multiple JSON objects."
)


class ContextBuilder:
    def build(
        self,
        run: AgentRun,
        observations: tuple[Observation, ...],
        *,
        remaining_output_tokens: int,
    ) -> ModelRequest:
        if remaining_output_tokens <= 0:
            raise ValueError("remaining_output_tokens must be positive")

        task_content = "\n".join(
            [
                f"Task: {run.spec.task}",
                f"Repository: {run.spec.repo_ref}",
                f"Test command: {json.dumps(run.spec.test_command)}",
                "Previous observations:",
            ]
        )
        blocks: list[str] = []
        for item in observations[-MAX_CONTEXT_OBSERVATIONS:]:
            blocks.append(
                json.dumps(
                    {
                        "status": item.status.value,
                        "summary": item.summary,
                        "structured_data": item.structured_data,
                        "truncated": item.truncated,
                        "error_code": item.error_code.value if item.error_code else None,
                    },
                    ensure_ascii=False,
                    sort_keys=True,
                )
            )

        available = MAX_CONTEXT_CHARACTERS - len(SYSTEM_INSTRUCTION) - len(task_content)
        while blocks and sum(len(block) + 1 for block in blocks) > available:
            blocks.pop(0)
        observation_text = "\n".join(blocks)
        if len(observation_text) > available:
            observation_text = observation_text[: max(available - 15, 0)] + "[truncated]"

        return ModelRequest(
            messages=(
                ModelMessage(role=MessageRole.SYSTEM, content=SYSTEM_INSTRUCTION),
                ModelMessage(
                    role=MessageRole.USER,
                    content=f"{task_content}\n{observation_text}",
                ),
            ),
            max_output_tokens=remaining_output_tokens,
            temperature=0.0,
        )
```

- [ ] **Step 5: 运行测试与局部门禁**

```powershell
uv run pytest tests/unit/runtime/test_context_builder.py -q
uv run ruff format --check src/repairpilot/runtime tests/unit/runtime tests/support
uv run ruff check src/repairpilot/runtime tests/unit/runtime tests/support
uv run ty check --python .venv --project . src/repairpilot/runtime
uv run pyright src/repairpilot/runtime tests/unit/runtime tests/support
```

Expected: 全部退出码为 0。

- [ ] **Step 6: 提交**

```powershell
git add src/repairpilot/runtime/context_builder.py tests/support tests/unit/runtime/test_context_builder.py
git commit -m "feat(runtime): 增加确定性有界上下文构造"
```

---

### Task 4: Scripted Mock Model Provider

**Files:**

- Create: `src/repairpilot/adapters/model/__init__.py`
- Create: `src/repairpilot/adapters/model/mock.py`
- Create: `tests/unit/adapters/model/test_mock_provider.py`

**Interfaces:**

- Consumes: `ModelProvider`、`ModelRequest`、`ModelResponse`
- Produces: `ScriptedResponsesExhausted`
- Produces: `ScriptedModelProvider`

- [ ] **Step 1: 写失败测试**

```python
# tests/unit/adapters/model/test_mock_provider.py
import asyncio

import pytest

from repairpilot.adapters.model.mock import (
    ScriptedModelProvider,
    ScriptedResponsesExhausted,
)
from repairpilot.domain.enums import MessageRole
from repairpilot.domain.model import ModelMessage, ModelRequest, ModelResponse


def request(content: str) -> ModelRequest:
    return ModelRequest(
        messages=(ModelMessage(role=MessageRole.USER, content=content),),
        max_output_tokens=100,
    )


def test_provider_returns_scripted_responses_in_order() -> None:
    async def scenario() -> None:
        provider = ScriptedModelProvider(
            (
                ModelResponse(content="first", input_tokens=1, output_tokens=1),
                ModelResponse(content="second", input_tokens=2, output_tokens=2),
            )
        )
        assert (await provider.generate(request("one"))).content == "first"
        assert (await provider.generate(request("two"))).content == "second"
        assert provider.requests == (request("one"), request("two"))

    asyncio.run(scenario())


def test_provider_reports_exhausted_script() -> None:
    async def scenario() -> None:
        provider = ScriptedModelProvider(())
        with pytest.raises(ScriptedResponsesExhausted):
            await provider.generate(request("one"))

    asyncio.run(scenario())
```

- [ ] **Step 2: 运行并确认失败**

```powershell
uv run pytest tests/unit/adapters/model/test_mock_provider.py -q
```

Expected: FAIL，Mock Adapter 不存在。

- [ ] **Step 3: 实现 ScriptedModelProvider**

```python
# src/repairpilot/adapters/model/mock.py
from collections.abc import Sequence

from repairpilot.domain.model import ModelRequest, ModelResponse


class ScriptedResponsesExhausted(RuntimeError):
    pass


class ScriptedModelProvider:
    name = "mock"
    model = "scripted"

    def __init__(self, responses: Sequence[ModelResponse]) -> None:
        self._responses = tuple(responses)
        self._requests: list[ModelRequest] = []
        self._index = 0

    @property
    def requests(self) -> tuple[ModelRequest, ...]:
        return tuple(self._requests)

    async def generate(self, request: ModelRequest) -> ModelResponse:
        self._requests.append(request)
        if self._index >= len(self._responses):
            raise ScriptedResponsesExhausted("scripted responses exhausted")
        response = self._responses[self._index]
        self._index += 1
        return response
```

```python
# src/repairpilot/adapters/model/__init__.py
"""Model provider adapters."""
```

- [ ] **Step 4: 运行测试与局部门禁**

```powershell
uv run pytest tests/unit/adapters/model/test_mock_provider.py -q
uv run ruff format --check src/repairpilot/adapters/model tests/unit/adapters/model
uv run ruff check src/repairpilot/adapters/model tests/unit/adapters/model
uv run ty check --python .venv --project . src/repairpilot/adapters/model
uv run pyright src/repairpilot/adapters/model tests/unit/adapters/model
```

Expected: 全部退出码为 0。本阶段使用 `asyncio.run()` 包装协程，不新增 pytest async 插件。

- [ ] **Step 5: 提交**

```powershell
git add src/repairpilot/adapters/model tests/unit/adapters/model
git commit -m "feat(adapters): 增加确定性 Mock 模型 Provider"
```

---

### Task 5: StopPolicy

**Files:**

- Create: `src/repairpilot/runtime/stop_policy.py`
- Create: `tests/unit/runtime/test_stop_policy.py`

**Interfaces:**

- Consumes: `AgentRun`、`BudgetUsage`、`ErrorCode`
- Produces: `LoopStop`
- Produces: `StopPolicy.check(...) -> LoopStop | None`

- [ ] **Step 1: 写失败测试**

```python
# tests/unit/runtime/test_stop_policy.py
from datetime import timedelta

from repairpilot.domain.budgets import BudgetUsage
from repairpilot.domain.errors import ErrorCode
from repairpilot.runtime.stop_policy import StopPolicy
from tests.support.factories import NOW, make_run


def test_step_limit_stops_next_iteration() -> None:
    run = make_run(max_steps=1)
    stop = StopPolicy().check(
        run=run,
        usage=BudgetUsage(steps_completed=1),
        now=NOW,
        started_at=NOW,
    )
    assert stop is not None
    assert stop.error_code is ErrorCode.BUDGET_EXHAUSTED


def test_tool_call_limit_is_checked_before_tool() -> None:
    run = make_run(max_tool_calls=1)
    stop = StopPolicy().check(
        run=run,
        usage=BudgetUsage(tool_calls_completed=1),
        now=NOW,
        started_at=NOW,
        checking_tool=True,
    )
    assert stop is not None
    assert stop.error_code is ErrorCode.BUDGET_EXHAUSTED


def test_no_progress_limit_has_stable_code() -> None:
    run = make_run(no_progress_limit=2).model_copy(update={"no_progress_streak": 2})
    stop = StopPolicy().check(
        run=run,
        usage=BudgetUsage(),
        now=NOW,
        started_at=NOW,
    )
    assert stop is not None
    assert stop.error_code is ErrorCode.NO_PROGRESS


def test_wall_time_limit_uses_injected_clock() -> None:
    run = make_run(max_wall_time_seconds=10)
    stop = StopPolicy().check(
        run=run,
        usage=BudgetUsage(),
        now=NOW + timedelta(seconds=10),
        started_at=NOW,
    )
    assert stop is not None
    assert stop.error_code is ErrorCode.BUDGET_EXHAUSTED
```

- [ ] **Step 2: 运行并确认失败**

```powershell
uv run pytest tests/unit/runtime/test_stop_policy.py -q
```

Expected: FAIL，`repairpilot.runtime.stop_policy` 不存在。

- [ ] **Step 3: 实现 StopPolicy**

```python
# src/repairpilot/runtime/stop_policy.py
from dataclasses import dataclass
from datetime import datetime

from repairpilot.domain.budgets import BudgetUsage
from repairpilot.domain.errors import ErrorCode
from repairpilot.domain.run import AgentRun


@dataclass(frozen=True, slots=True)
class LoopStop:
    error_code: ErrorCode
    reason: str


class StopPolicy:
    def check(
        self,
        *,
        run: AgentRun,
        usage: BudgetUsage,
        now: datetime,
        started_at: datetime,
        checking_tool: bool = False,
    ) -> LoopStop | None:
        if usage.steps_completed >= run.budget.max_steps:
            return LoopStop(ErrorCode.BUDGET_EXHAUSTED, "max_steps reached")
        if checking_tool and usage.tool_calls_completed >= run.budget.max_tool_calls:
            return LoopStop(ErrorCode.BUDGET_EXHAUSTED, "max_tool_calls reached")
        if usage.input_tokens >= run.budget.max_input_tokens:
            return LoopStop(ErrorCode.BUDGET_EXHAUSTED, "max_input_tokens reached")
        if usage.output_tokens >= run.budget.max_output_tokens:
            return LoopStop(ErrorCode.BUDGET_EXHAUSTED, "max_output_tokens reached")
        if usage.cost_usd >= run.budget.max_cost_usd:
            return LoopStop(ErrorCode.BUDGET_EXHAUSTED, "max_cost_usd reached")
        elapsed = max(0, int((now - started_at).total_seconds()))
        if elapsed >= run.budget.max_wall_time_seconds:
            return LoopStop(ErrorCode.BUDGET_EXHAUSTED, "max_wall_time_seconds reached")
        if run.no_progress_streak >= run.budget.no_progress_limit:
            return LoopStop(ErrorCode.NO_PROGRESS, "no_progress_limit reached")
        return None
```

- [ ] **Step 4: 运行测试与局部门禁**

```powershell
uv run pytest tests/unit/runtime/test_stop_policy.py -q
uv run ruff format --check src/repairpilot/runtime tests/unit/runtime tests/support
uv run ruff check src/repairpilot/runtime tests/unit/runtime tests/support
uv run ty check --python .venv --project . src/repairpilot/runtime
uv run pyright src/repairpilot/runtime tests/unit/runtime tests/support
```

Expected: 全部退出码为 0。

- [ ] **Step 5: 提交**

```powershell
git add src/repairpilot/runtime/stop_policy.py tests/unit/runtime/test_stop_policy.py
git commit -m "feat(runtime): 增加预算与无进展停止策略"
```

---

### Task 6: EventJournal 与内存 EventStore

**Files:**

- Create: `src/repairpilot/runtime/event_journal.py`
- Create: `tests/component/runtime/__init__.py`
- Create: `tests/component/runtime/fakes.py`
- Create: `tests/unit/runtime/test_event_journal.py`

**Interfaces:**

- Consumes: `EventStore`、全部 `AgentEvent` 子类、`EventType`
- Produces: `InMemoryEventStore`
- Produces: `EventJournal.append(event_type, payload) -> AgentEvent`
- Produces: `EventJournal.last_sequence: int`

- [ ] **Step 1: 写内存 EventStore 与 Journal 失败测试**

```python
# tests/component/runtime/fakes.py
from uuid import UUID

from repairpilot.domain.checkpoint import Checkpoint
from repairpilot.domain.events import AgentEvent
from repairpilot.domain.errors import EventSequenceConflict


class InMemoryEventStore:
    def __init__(self) -> None:
        self._events: dict[UUID, list[AgentEvent]] = {}
        self._checkpoints: dict[UUID, Checkpoint] = {}

    async def append(
        self,
        event: AgentEvent,
        *,
        expected_last_sequence: int,
    ) -> None:
        events = self._events.setdefault(event.run_id, [])
        current = events[-1].sequence if events else 0
        if expected_last_sequence != current or event.sequence != current + 1:
            raise EventSequenceConflict("event sequence conflict")
        events.append(event)

    async def list_events(
        self,
        run_id: UUID,
        *,
        after_sequence: int = 0,
        limit: int = 100,
    ) -> tuple[AgentEvent, ...]:
        return tuple(
            event for event in self._events.get(run_id, ()) if event.sequence > after_sequence
        )[:limit]

    async def latest_checkpoint(self, run_id: UUID) -> Checkpoint | None:
        return self._checkpoints.get(run_id)

    async def save_checkpoint(self, checkpoint: Checkpoint) -> None:
        self._checkpoints[checkpoint.run_id] = checkpoint
```

```python
# tests/unit/runtime/test_event_journal.py
import asyncio
from collections.abc import Callable
from datetime import UTC, datetime
from uuid import UUID

import pytest

from repairpilot.domain.actions import FinishAction
from repairpilot.domain.enums import EventType
from repairpilot.domain.events import ActionParsedPayload, EmptyPayload
from repairpilot.domain.errors import EventSequenceConflict
from repairpilot.runtime.event_journal import EventJournal
from tests.component.runtime.fakes import InMemoryEventStore

FIXED_TIME = datetime(2026, 11, 27, 12, tzinfo=UTC)


def fixed_ids() -> Callable[[], UUID]:
    value = 0

    def next_id() -> UUID:
        nonlocal value
        value += 1
        return UUID(int=value)

    return next_id


def test_event_journal_assigns_consecutive_sequence() -> None:
    async def scenario() -> None:
        run_id = UUID("00000000-0000-4000-8000-000000000200")
        store = InMemoryEventStore()
        journal = EventJournal(
            run_id=run_id,
            event_store=store,
            clock=lambda: FIXED_TIME,
            id_factory=fixed_ids(),
        )
        await journal.append(
            EventType.ACTION_PARSED,
            ActionParsedPayload(step=0, action=FinishAction(summary="done")),
        )
        await journal.append(
            EventType.ACTION_PARSED,
            ActionParsedPayload(step=1, action=FinishAction(summary="done")),
        )
        events = await store.list_events(run_id)
        assert [event.sequence for event in events] == [1, 2]
        assert journal.last_sequence == 2

    asyncio.run(scenario())


def test_event_journal_propagates_sequence_conflict() -> None:
    async def scenario() -> None:
        run_id = UUID("00000000-0000-4000-8000-000000000200")
        store = InMemoryEventStore()
        first = EventJournal(
            run_id=run_id,
            event_store=store,
            clock=lambda: FIXED_TIME,
            id_factory=fixed_ids(),
        )
        second = EventJournal(
            run_id=run_id,
            event_store=store,
            clock=lambda: FIXED_TIME,
            id_factory=fixed_ids(),
        )
        await first.append(EventType.RUN_STARTED, EmptyPayload())
        with pytest.raises(EventSequenceConflict):
            await second.append(EventType.RUN_STARTED, EmptyPayload())

    asyncio.run(scenario())
```

- [ ] **Step 2: 运行并确认失败**

```powershell
uv run pytest tests/unit/runtime/test_event_journal.py -q
```

Expected: FAIL，`repairpilot.runtime.event_journal` 不存在。

- [ ] **Step 3: 实现 EventJournal**

```python
# src/repairpilot/runtime/event_journal.py
from collections.abc import Callable
from datetime import datetime
from typing import cast
from uuid import UUID

from repairpilot.domain.base import DomainModel
from repairpilot.domain.enums import EventType
from repairpilot.domain.events import (
    ActionParsedEvent,
    ActionRejectedEvent,
    AgentEvent,
    ApprovalRequestedEvent,
    CheckpointSavedEvent,
    ContextCompactedEvent,
    ContextCompactionStartedEvent,
    EventBase,
    ModelRequestedEvent,
    ModelRespondedEvent,
    ObservationRecordedEvent,
    PolicyDecidedEvent,
    RunCancelledEvent,
    RunCompletedEvent,
    RunCreatedEvent,
    RunFailedEvent,
    RunResumedEvent,
    RunStartedEvent,
    ToolFailedEvent,
    ToolFinishedEvent,
    ToolStartedEvent,
    ApprovalDeniedEvent,
    ApprovalGrantedEvent,
)
from repairpilot.ports.event_store import EventStore

Clock = Callable[[], datetime]
IdFactory = Callable[[], UUID]

_EVENT_CLASSES: dict[EventType, type[EventBase]] = {
    EventType.RUN_CREATED: RunCreatedEvent,
    EventType.RUN_STARTED: RunStartedEvent,
    EventType.MODEL_REQUESTED: ModelRequestedEvent,
    EventType.MODEL_RESPONDED: ModelRespondedEvent,
    EventType.ACTION_PARSED: ActionParsedEvent,
    EventType.ACTION_REJECTED: ActionRejectedEvent,
    EventType.POLICY_DECIDED: PolicyDecidedEvent,
    EventType.APPROVAL_REQUESTED: ApprovalRequestedEvent,
    EventType.APPROVAL_GRANTED: ApprovalGrantedEvent,
    EventType.APPROVAL_DENIED: ApprovalDeniedEvent,
    EventType.TOOL_STARTED: ToolStartedEvent,
    EventType.TOOL_FINISHED: ToolFinishedEvent,
    EventType.TOOL_FAILED: ToolFailedEvent,
    EventType.OBSERVATION_RECORDED: ObservationRecordedEvent,
    EventType.CONTEXT_COMPACTION_STARTED: ContextCompactionStartedEvent,
    EventType.CONTEXT_COMPACTED: ContextCompactedEvent,
    EventType.CHECKPOINT_SAVED: CheckpointSavedEvent,
    EventType.RUN_RESUMED: RunResumedEvent,
    EventType.RUN_COMPLETED: RunCompletedEvent,
    EventType.RUN_FAILED: RunFailedEvent,
    EventType.RUN_CANCELLED: RunCancelledEvent,
}


class EventJournal:
    def __init__(
        self,
        *,
        run_id: UUID,
        event_store: EventStore,
        clock: Clock,
        id_factory: IdFactory,
    ) -> None:
        self._run_id = run_id
        self._event_store = event_store
        self._clock = clock
        self._id_factory = id_factory
        self._last_sequence = 0

    @property
    def last_sequence(self) -> int:
        return self._last_sequence

    async def append(
        self,
        event_type: EventType,
        payload: DomainModel,
    ) -> AgentEvent:
        event_class = _EVENT_CLASSES[event_type]
        event = cast(
            AgentEvent,
            event_class(
                event_id=self._id_factory(),
                run_id=self._run_id,
                sequence=self._last_sequence + 1,
                created_at=self._clock(),
                payload=payload,
            ),
        )
        await self._event_store.append(
            event,
            expected_last_sequence=self._last_sequence,
        )
        self._last_sequence = event.sequence
        return event
```

- [ ] **Step 4: 运行测试与局部门禁**

```powershell
uv run pytest tests/unit/runtime/test_event_journal.py -q
uv run ruff format --check src/repairpilot/runtime tests/unit/runtime tests/component/runtime
uv run ruff check src/repairpilot/runtime tests/unit/runtime tests/component/runtime
uv run ty check --python .venv --project . src/repairpilot/runtime
uv run pyright src/repairpilot/runtime tests/unit/runtime tests/component/runtime
uv run lint-imports
```

Expected: 全部退出码为 0，Runtime 仍通过分层契约。

- [ ] **Step 5: 提交**

```powershell
git add src/repairpilot/runtime/event_journal.py tests/component/runtime tests/unit/runtime/test_event_journal.py
git commit -m "feat(runtime): 增加有序事件日志写入"
```

---

### Task 7: AgentLoop 主成功路径

**Files:**

- Create: `src/repairpilot/runtime/tooling.py`
- Create: `src/repairpilot/runtime/loop.py`
- Modify: `src/repairpilot/runtime/__init__.py`
- Create: `tests/component/runtime/test_agent_loop_success.py`

**Interfaces:**

- Consumes: Task 2-6
- Produces: `ToolExecutionResult`
- Produces: `CompletionValidation`
- Produces: `ToolExecutor`
- Produces: `CompletionValidator`
- Produces: `AgentLoop.run(run) -> AgentRun`

- [ ] **Step 1: 创建内部回调类型**

```python
# src/repairpilot/runtime/tooling.py
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from uuid import UUID

from repairpilot.domain.actions import ToolCallAction
from repairpilot.domain.enums import AcceptanceKind, TestStatus
from repairpilot.domain.run import AgentRun
from repairpilot.domain.tooling import Observation


@dataclass(frozen=True, slots=True)
class ToolExecutionResult:
    observation: Observation
    made_progress: bool


@dataclass(frozen=True, slots=True)
class CompletionValidation:
    passed: bool
    summary: str
    acceptance_kind: AcceptanceKind
    test_status: TestStatus
    patch_artifact_id: UUID | None = None


ToolExecutor = Callable[[ToolCallAction], Awaitable[ToolExecutionResult]]
CompletionValidator = Callable[
    [AgentRun, tuple[Observation, ...]],
    Awaitable[CompletionValidation],
]
```

- [ ] **Step 2: 写成功路径失败测试**

```python
# tests/component/runtime/test_agent_loop_success.py
import asyncio
from collections.abc import Callable
from datetime import UTC, datetime
from uuid import UUID

from repairpilot.adapters.model.mock import ScriptedModelProvider
from repairpilot.domain.actions import FinishAction, ToolCallAction
from repairpilot.domain.enums import AcceptanceKind, RunStatus, ToolCallStatus
from repairpilot.domain.enums import TestStatus as RunTestStatus
from repairpilot.domain.model import ModelResponse
from repairpilot.domain.tooling import Observation
from repairpilot.runtime.loop import AgentLoop
from repairpilot.runtime.tooling import CompletionValidation, ToolExecutionResult
from tests.component.runtime.fakes import InMemoryEventStore
from tests.support.factories import make_run

BASE = datetime(2026, 11, 27, 12, tzinfo=UTC)


def fixed_clock() -> datetime:
    return BASE


def incrementing_ids() -> Callable[[], UUID]:
    value = 0

    def next_id() -> UUID:
        nonlocal value
        value += 1
        return UUID(int=value)

    return next_id


def test_tool_observation_reaches_next_request_and_finish_completes() -> None:
    async def scenario() -> None:
        responses = (
            ModelResponse(
                content=ToolCallAction(
                    tool_name="read_file",
                    arguments={"path": "src/example.py"},
                    reason="inspect",
                ).model_dump_json(),
                input_tokens=10,
                output_tokens=5,
            ),
            ModelResponse(
                content=FinishAction(summary="fixed").model_dump_json(),
                input_tokens=10,
                output_tokens=5,
            ),
        )
        provider = ScriptedModelProvider(responses)
        store = InMemoryEventStore()
        executed: list[ToolCallAction] = []

        async def execute(action: ToolCallAction) -> ToolExecutionResult:
            executed.append(action)
            return ToolExecutionResult(
                observation=Observation(
                    status=ToolCallStatus.SUCCEEDED,
                    summary="file read",
                ),
                made_progress=True,
            )

        async def validate(run, observations) -> CompletionValidation:
            assert observations[-1].summary == "file read"
            return CompletionValidation(
                passed=True,
                summary="verified",
                acceptance_kind=AcceptanceKind.TESTED,
                test_status=RunTestStatus.PASSED,
            )

        loop = AgentLoop(
            provider=provider,
            event_store=store,
            tool_executor=execute,
            completion_validator=validate,
            clock=fixed_clock,
            id_factory=incrementing_ids(),
        )
        result = await loop.run(make_run())

        assert result.status is RunStatus.COMPLETED
        assert len(executed) == 1
        assert len(provider.requests) == 2
        assert "file read" in provider.requests[1].messages[-1].content
        events = await store.list_events(result.id)
        assert [event.sequence for event in events] == list(range(1, len(events) + 1))
        assert [event.type for event in events] == [
            "RUN_CREATED",
            "RUN_STARTED",
            "MODEL_REQUESTED",
            "MODEL_RESPONDED",
            "ACTION_PARSED",
            "POLICY_DECIDED",
            "TOOL_STARTED",
            "TOOL_FINISHED",
            "OBSERVATION_RECORDED",
            "MODEL_REQUESTED",
            "MODEL_RESPONDED",
            "ACTION_PARSED",
            "RUN_COMPLETED",
        ]
        assert result.last_event_sequence == len(events)
        assert result.budget_usage.steps_completed == 2
        assert result.budget_usage.tool_calls_completed == 1

    asyncio.run(scenario())
```

- [ ] **Step 3: 运行并确认失败**

```powershell
uv run pytest tests/component/runtime/test_agent_loop_success.py -q
```

Expected: FAIL，`AgentLoop` 不存在或循环不完整。

- [ ] **Step 4: 实现主 Loop**

实现 `AgentLoop`，构造时使用 `ActionParser`、`ContextBuilder` 和 `StopPolicy` 默认实例：

```python
# src/repairpilot/runtime/loop.py
from collections.abc import Callable
from datetime import datetime
from uuid import UUID

from repairpilot.domain.actions import FinishAction, RequestApprovalAction
from repairpilot.domain.budgets import BudgetDelta, BudgetUsage, add_budget_usage
from repairpilot.domain.enums import (
    AcceptanceKind,
    EventType,
    PolicyDecision,
    RunStatus,
    TestStatus,
    ToolCallStatus,
    WorkspaceState,
)
from repairpilot.domain.errors import ErrorCode, InvalidTransition
from repairpilot.domain.events import (
    ActionParsedPayload,
    ActionRejectedPayload,
    ApprovalRequestedPayload,
    EmptyPayload,
    ModelRequestedPayload,
    ModelRespondedPayload,
    ObservationRecordedPayload,
    PolicyDecidedPayload,
    RunCompletedPayload,
    RunCreatedPayload,
    RunFailedPayload,
    ToolFailedPayload,
    ToolFinishedPayload,
    ToolStartedPayload,
)
from repairpilot.domain.run import (
    AgentRun,
    ApprovalRequest,
    RunOutcome,
    record_no_progress,
    record_progress,
    transition_run,
)
from repairpilot.domain.tooling import Observation, arguments_digest
from repairpilot.ports.event_store import EventStore
from repairpilot.ports.model_provider import ModelProvider
from repairpilot.runtime.action_parser import ActionParser, ActionParseError
from repairpilot.runtime.context_builder import ContextBuilder
from repairpilot.runtime.event_journal import EventJournal
from repairpilot.runtime.stop_policy import LoopStop, StopPolicy
from repairpilot.runtime.tooling import (
    CompletionValidator,
    ToolExecutor,
)


def _elapsed_usage(
    usage: BudgetUsage,
    *,
    now: datetime,
    started_at: datetime,
) -> BudgetUsage:
    elapsed = max(usage.elapsed_seconds, int((now - started_at).total_seconds()))
    return usage.model_copy(update={"elapsed_seconds": max(0, elapsed)})


def _with_runtime_projection(
    run: AgentRun,
    *,
    usage: BudgetUsage,
    last_event_sequence: int,
) -> AgentRun:
    return run.model_copy(
        update={
            "budget_usage": usage,
            "last_event_sequence": last_event_sequence,
        }
    )


class AgentLoop:
    def __init__(
        self,
        *,
        provider: ModelProvider,
        event_store: EventStore,
        tool_executor: ToolExecutor,
        completion_validator: CompletionValidator,
        clock: Callable[[], datetime],
        id_factory: Callable[[], UUID],
        action_parser: ActionParser | None = None,
        context_builder: ContextBuilder | None = None,
        stop_policy: StopPolicy | None = None,
    ) -> None:
        self.provider = provider
        self.event_store = event_store
        self.tool_executor = tool_executor
        self.completion_validator = completion_validator
        self.clock = clock
        self.id_factory = id_factory
        self.action_parser = action_parser or ActionParser()
        self.context_builder = context_builder or ContextBuilder()
        self.stop_policy = stop_policy or StopPolicy()

    async def run(self, run: AgentRun) -> AgentRun:
        if run.status is not RunStatus.CREATED:
            raise InvalidTransition("agent loop requires a created run")
        if run.workspace_ref.state is not WorkspaceState.READY:
            raise InvalidTransition("agent loop requires a ready workspace")

        started_at = self.clock()
        usage = run.budget_usage
        observations: tuple[Observation, ...] = ()
        journal = EventJournal(
            run_id=run.id,
            event_store=self.event_store,
            clock=self.clock,
            id_factory=self.id_factory,
        )
        await journal.append(
            EventType.RUN_CREATED,
            RunCreatedPayload(spec=run.spec, budget=run.budget),
        )
        run = transition_run(
            run,
            RunStatus.RUNNING,
            at=self.clock(),
            expected_version=run.version,
        )
        await journal.append(EventType.RUN_STARTED, EmptyPayload())

        while True:
            now = self.clock()
            usage = _elapsed_usage(usage, now=now, started_at=started_at)
            run = _with_runtime_projection(
                run,
                usage=usage,
                last_event_sequence=journal.last_sequence,
            )
            stop = self.stop_policy.check(
                run=run,
                usage=usage,
                now=now,
                started_at=started_at,
            )
            if stop is not None:
                return await self._fail(
                    run,
                    usage=usage,
                    journal=journal,
                    stop=stop,
                )

            remaining_output = run.budget.max_output_tokens - usage.output_tokens
            request = self.context_builder.build(
                run,
                observations,
                remaining_output_tokens=remaining_output,
            )
            await journal.append(
                EventType.MODEL_REQUESTED,
                ModelRequestedPayload(
                    step=usage.steps_completed,
                    provider=self._provider_value("name", "provider"),
                    model=self._provider_value("model", "unknown"),
                ),
            )
            try:
                response = await self.provider.generate(request)
            except Exception:
                return await self._fail(
                    run,
                    usage=usage,
                    journal=journal,
                    stop=LoopStop(ErrorCode.MODEL_ERROR, "model provider failed"),
                )

            await journal.append(
                EventType.MODEL_RESPONDED,
                ModelRespondedPayload(
                    step=usage.steps_completed,
                    input_tokens=response.input_tokens,
                    output_tokens=response.output_tokens,
                    cost_usd=response.cost_usd,
                ),
            )
            usage = add_budget_usage(
                usage,
                BudgetDelta(
                    steps=1,
                    input_tokens=response.input_tokens,
                    output_tokens=response.output_tokens,
                    cost_usd=response.cost_usd or 0,
                ),
            )
            now = self.clock()
            usage = _elapsed_usage(usage, now=now, started_at=started_at)
            run = _with_runtime_projection(
                run,
                usage=usage,
                last_event_sequence=journal.last_sequence,
            )
            stop = self.stop_policy.check(
                run=run,
                usage=usage,
                now=now,
                started_at=started_at,
            )
            if stop is not None:
                return await self._fail(
                    run,
                    usage=usage,
                    journal=journal,
                    stop=stop,
                )

            try:
                action = self.action_parser.parse(response)
            except ActionParseError:
                await journal.append(
                    EventType.ACTION_REJECTED,
                    ActionRejectedPayload(
                        step=usage.steps_completed,
                        error_code=ErrorCode.ACTION_INVALID,
                        message="model output is not a valid action",
                    ),
                )
                return await self._fail(
                    run,
                    usage=usage,
                    journal=journal,
                    stop=LoopStop(ErrorCode.ACTION_INVALID, "invalid action"),
                )

            await journal.append(
                EventType.ACTION_PARSED,
                ActionParsedPayload(step=usage.steps_completed, action=action),
            )

            if isinstance(action, FinishAction):
                try:
                    validation = await self.completion_validator(run, observations)
                except Exception:
                    return await self._fail(
                        run,
                        usage=usage,
                        journal=journal,
                        stop=LoopStop(
                            ErrorCode.INTERNAL_ERROR,
                            "completion validation failed",
                        ),
                    )
                evidence_ok = validation.acceptance_kind is AcceptanceKind.NON_TEST or (
                    validation.acceptance_kind is AcceptanceKind.TESTED
                    and validation.test_status is TestStatus.PASSED
                )
                if not validation.passed or not evidence_ok:
                    return await self._fail(
                        run,
                        usage=usage,
                        journal=journal,
                        stop=LoopStop(
                            ErrorCode.COMPLETION_UNVERIFIED,
                            "completion was not verified",
                        ),
                    )
                completed = transition_run(
                    run,
                    RunStatus.COMPLETED,
                    at=self.clock(),
                    expected_version=run.version,
                    outcome=RunOutcome(
                        summary=validation.summary,
                        acceptance_kind=validation.acceptance_kind,
                        test_status=validation.test_status,
                        patch_artifact_id=validation.patch_artifact_id,
                    ),
                )
                await journal.append(
                    EventType.RUN_COMPLETED,
                    RunCompletedPayload(
                        summary=validation.summary,
                        acceptance_kind=validation.acceptance_kind,
                        test_status=validation.test_status,
                        patch_artifact_id=validation.patch_artifact_id,
                    ),
                )
                return _with_runtime_projection(
                    completed,
                    usage=usage,
                    last_event_sequence=journal.last_sequence,
                )

            if isinstance(action, RequestApprovalAction):
                tool_call_id = self.id_factory()
                request = ApprovalRequest(
                    request_id=self.id_factory(),
                    tool_call_id=tool_call_id,
                    tool_name=action.tool_name,
                    arguments_digest=arguments_digest(action.arguments),
                    reason=action.reason,
                    requested_at=self.clock(),
                )
                waiting = transition_run(
                    run,
                    RunStatus.WAITING_APPROVAL,
                    at=self.clock(),
                    expected_version=run.version,
                    pending_approval=request,
                )
                await journal.append(
                    EventType.APPROVAL_REQUESTED,
                    ApprovalRequestedPayload(
                        tool_call_id=tool_call_id,
                        tool_name=action.tool_name,
                        arguments_digest=request.arguments_digest,
                        reason=action.reason,
                    ),
                )
                return _with_runtime_projection(
                    waiting,
                    usage=usage,
                    last_event_sequence=journal.last_sequence,
                )

            tool_call_id = self.id_factory()
            digest = arguments_digest(action.arguments)
            await journal.append(
                EventType.POLICY_DECIDED,
                PolicyDecidedPayload(
                    tool_call_id=tool_call_id,
                    tool_name=action.tool_name,
                    decision=PolicyDecision.ALLOW,
                    reason_code="MOCK_TOOL_APPROVED",
                ),
            )
            await journal.append(
                EventType.TOOL_STARTED,
                ToolStartedPayload(
                    tool_call_id=tool_call_id,
                    tool_name=action.tool_name,
                    arguments_digest=digest,
                ),
            )
            try:
                result = await self.tool_executor(action)
            except Exception:
                observation = Observation(
                    status=ToolCallStatus.FAILED,
                    summary="tool execution failed",
                    error_code=ErrorCode.TOOL_EXECUTION_FAILED,
                )
                await journal.append(
                    EventType.TOOL_FAILED,
                    ToolFailedPayload(
                        tool_call_id=tool_call_id,
                        tool_name=action.tool_name,
                        error_code=ErrorCode.TOOL_EXECUTION_FAILED,
                        duration_ms=0,
                    ),
                )
                await journal.append(
                    EventType.OBSERVATION_RECORDED,
                    ObservationRecordedPayload(
                        tool_call_id=tool_call_id,
                        observation=observation,
                    ),
                )
                return await self._fail(
                    run,
                    usage=usage,
                    journal=journal,
                    stop=LoopStop(
                        ErrorCode.TOOL_EXECUTION_FAILED,
                        "tool execution failed",
                    ),
                )

            usage = add_budget_usage(usage, BudgetDelta(tool_calls=1))
            run = _with_runtime_projection(
                run,
                usage=usage,
                last_event_sequence=journal.last_sequence,
            )
            observation = result.observation
            if observation.status is ToolCallStatus.SUCCEEDED:
                await journal.append(
                    EventType.TOOL_FINISHED,
                    ToolFinishedPayload(
                        tool_call_id=tool_call_id,
                        tool_name=action.tool_name,
                        observation=observation,
                        duration_ms=observation.duration_ms,
                    ),
                )
            else:
                await journal.append(
                    EventType.TOOL_FAILED,
                    ToolFailedPayload(
                        tool_call_id=tool_call_id,
                        tool_name=action.tool_name,
                        error_code=observation.error_code or ErrorCode.TOOL_EXECUTION_FAILED,
                        duration_ms=observation.duration_ms,
                    ),
                )
            await journal.append(
                EventType.OBSERVATION_RECORDED,
                ObservationRecordedPayload(
                    tool_call_id=tool_call_id,
                    observation=observation,
                ),
            )
            observations = (*observations, observation)
            if result.made_progress:
                run = record_progress(
                    run,
                    at=self.clock(),
                    expected_version=run.version,
                )
            else:
                run = record_no_progress(
                    run,
                    at=self.clock(),
                    expected_version=run.version,
                )
            stop = self.stop_policy.check(
                run=run,
                usage=usage,
                now=self.clock(),
                started_at=started_at,
            )
            if stop is not None:
                return await self._fail(
                    run,
                    usage=usage,
                    journal=journal,
                    stop=stop,
                )

    def _provider_value(self, attribute: str, default: str) -> str:
        value = getattr(self.provider, attribute, default)
        return value if isinstance(value, str) else default

    async def _fail(
        self,
        run: AgentRun,
        *,
        usage: BudgetUsage,
        journal: EventJournal,
        stop: LoopStop,
    ) -> AgentRun:
        failed = transition_run(
            run,
            RunStatus.FAILED,
            at=self.clock(),
            expected_version=run.version,
            failure_code=stop.error_code,
            outcome=RunOutcome(
                summary=stop.reason,
                error_code=stop.error_code,
            ),
        )
        await journal.append(
            EventType.RUN_FAILED,
            RunFailedPayload(
                error_code=stop.error_code,
                summary=stop.reason,
            ),
        )
        return _with_runtime_projection(
            failed,
            usage=usage,
            last_event_sequence=journal.last_sequence,
        )
```

不得在 Loop 内访问数据库、Docker、文件系统、随机数或真实时间。

```python
# src/repairpilot/runtime/__init__.py
"""Deterministic single-run agent runtime."""

from repairpilot.runtime.loop import AgentLoop

__all__ = ["AgentLoop"]
```

- [ ] **Step 5: 运行成功路径与局部门禁**

```powershell
uv run pytest tests/component/runtime/test_agent_loop_success.py -q
uv run ruff format --check src/repairpilot/runtime tests/component/runtime tests/support
uv run ruff check src/repairpilot/runtime tests/component/runtime tests/support
uv run ty check --python .venv --project . src/repairpilot/runtime
uv run pyright src/repairpilot/runtime tests/component/runtime tests/support
uv run lint-imports
```

Expected: 成功路径事件顺序、状态和预算断言全部通过。

- [ ] **Step 6: 提交**

```powershell
git add src/repairpilot/runtime tests/component/runtime/test_agent_loop_success.py
git commit -m "feat(runtime): 增加事件驱动 Mock Agent Loop"
```

---

### Task 8: AgentLoop 控制路径与错误矩阵

**Files:**

- Modify: `src/repairpilot/runtime/loop.py`
- Create: `tests/component/runtime/test_agent_loop_control_flow.py`

**Interfaces:**

- Consumes: Task 7 的 `AgentLoop`
- Produces: 稳定处理 `ACTION_REJECTED`、`COMPLETION_UNVERIFIED`、`MODEL_ERROR`、
  `TOOL_EXECUTION_FAILED`、`NO_PROGRESS`、`BUDGET_EXHAUSTED` 和
  `WAITING_APPROVAL`

- [ ] **Step 1: 写控制路径失败测试**

```python
# tests/component/runtime/test_agent_loop_control_flow.py
import asyncio
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from uuid import UUID

from repairpilot.adapters.model.mock import ScriptedModelProvider
from repairpilot.domain.actions import (
    FinishAction,
    RequestApprovalAction,
    ToolCallAction,
)
from repairpilot.domain.enums import (
    AcceptanceKind,
    RunStatus,
    ToolCallStatus,
)
from repairpilot.domain.enums import TestStatus as RunTestStatus
from repairpilot.domain.errors import ErrorCode
from repairpilot.domain.events import AgentEvent
from repairpilot.domain.model import ModelRequest, ModelResponse
from repairpilot.domain.run import AgentRun
from repairpilot.domain.tooling import Observation
from repairpilot.runtime.loop import AgentLoop
from repairpilot.runtime.tooling import (
    CompletionValidation,
    CompletionValidator,
    ToolExecutionResult,
    ToolExecutor,
)
from tests.component.runtime.fakes import InMemoryEventStore
from tests.support.factories import make_run

NOW = datetime(2026, 11, 27, 12, tzinfo=UTC)


def response(action: FinishAction | ToolCallAction | RequestApprovalAction) -> ModelResponse:
    return ModelResponse(
        content=action.model_dump_json(),
        input_tokens=1,
        output_tokens=1,
    )


def incrementing_ids() -> Callable[[], UUID]:
    value = 0

    def next_id() -> UUID:
        nonlocal value
        value += 1
        return UUID(int=value)

    return next_id


async def verified(
    run: AgentRun,
    observations: tuple[Observation, ...],
) -> CompletionValidation:
    _ = run, observations
    return CompletionValidation(
        passed=True,
        summary="verified",
        acceptance_kind=AcceptanceKind.TESTED,
        test_status=RunTestStatus.PASSED,
    )


async def execute_tool(action: ToolCallAction) -> ToolExecutionResult:
    _ = action
    return ToolExecutionResult(
        observation=Observation(
            status=ToolCallStatus.SUCCEEDED,
            summary="tool succeeded",
        ),
        made_progress=True,
    )


async def run_case(
    responses: Sequence[ModelResponse],
    *,
    run: AgentRun | None = None,
    tool_executor: ToolExecutor = execute_tool,
    completion_validator: CompletionValidator = verified,
) -> tuple[AgentRun, tuple[AgentEvent, ...]]:
    store = InMemoryEventStore()
    loop = AgentLoop(
        provider=ScriptedModelProvider(responses),
        event_store=store,
        tool_executor=tool_executor,
        completion_validator=completion_validator,
        clock=lambda: NOW,
        id_factory=incrementing_ids(),
    )
    result = await loop.run(run or make_run())
    return result, await store.list_events(result.id)


def test_invalid_action_fails_without_tool_execution() -> None:
    async def scenario() -> None:
        executed: list[ToolCallAction] = []

        async def execute(action: ToolCallAction) -> ToolExecutionResult:
            executed.append(action)
            return await execute_tool(action)

        result, events = await run_case(
            (ModelResponse(content="not json", input_tokens=1, output_tokens=1),),
            tool_executor=execute,
        )
        assert result.status is RunStatus.FAILED
        assert result.failure_code is ErrorCode.ACTION_INVALID
        assert [event.type for event in events][-2:] == [
            "ACTION_REJECTED",
            "RUN_FAILED",
        ]
        assert executed == []

    asyncio.run(scenario())


def test_unverified_finish_does_not_complete() -> None:
    async def scenario() -> None:
        async def reject(
            run: AgentRun,
            observations: tuple[Observation, ...],
        ) -> CompletionValidation:
            _ = run, observations
            return CompletionValidation(
                passed=False,
                summary="tests missing",
                acceptance_kind=AcceptanceKind.TESTED,
                test_status=RunTestStatus.FAILED,
            )

        result, events = await run_case(
            (response(FinishAction(summary="done")),),
            completion_validator=reject,
        )
        assert result.status is RunStatus.FAILED
        assert result.failure_code is ErrorCode.COMPLETION_UNVERIFIED
        assert events[-1].type == "RUN_FAILED"

    asyncio.run(scenario())


def test_provider_exception_maps_to_model_error() -> None:
    class FailingProvider:
        name = "failing"
        model = "failing"

        async def generate(self, request: ModelRequest) -> ModelResponse:
            _ = request
            raise RuntimeError("provider secret must not be persisted")

    async def scenario() -> None:
        store = InMemoryEventStore()
        loop = AgentLoop(
            provider=FailingProvider(),
            event_store=store,
            tool_executor=execute_tool,
            completion_validator=verified,
            clock=lambda: NOW,
            id_factory=incrementing_ids(),
        )
        result = await loop.run(make_run())
        assert result.failure_code is ErrorCode.MODEL_ERROR
        events = await store.list_events(result.id)
        assert events[-1].type == "RUN_FAILED"
        assert "provider secret" not in events[-1].model_dump_json()

    asyncio.run(scenario())


def test_tool_executor_exception_maps_to_tool_failure() -> None:
    async def failing_tool(action: ToolCallAction) -> ToolExecutionResult:
        _ = action
        raise RuntimeError("tool secret must not be persisted")

    async def scenario() -> None:
        result, events = await run_case(
            (
                response(
                    ToolCallAction(
                        tool_name="read_file",
                        arguments={"path": "a.py"},
                        reason="inspect",
                    )
                ),
            ),
            tool_executor=failing_tool,
        )
        assert result.failure_code is ErrorCode.TOOL_EXECUTION_FAILED
        assert [event.type for event in events][-3:] == [
            "TOOL_FAILED",
            "OBSERVATION_RECORDED",
            "RUN_FAILED",
        ]
        assert "tool secret" not in events[-1].model_dump_json()

    asyncio.run(scenario())


def test_repeated_no_progress_reaches_no_progress_limit() -> None:
    async def no_progress_tool(action: ToolCallAction) -> ToolExecutionResult:
        _ = action
        return ToolExecutionResult(
            observation=Observation(
                status=ToolCallStatus.SUCCEEDED,
                summary="no change",
            ),
            made_progress=False,
        )

    async def scenario() -> None:
        result, events = await run_case(
            (
                response(
                    ToolCallAction(
                        tool_name="read_file",
                        arguments={"path": "a.py"},
                        reason="inspect",
                    )
                ),
            ),
            run=make_run(no_progress_limit=1),
            tool_executor=no_progress_tool,
        )
        assert result.failure_code is ErrorCode.NO_PROGRESS
        assert events[-1].type == "RUN_FAILED"

    asyncio.run(scenario())


def test_step_budget_exhaustion_stops_loop() -> None:
    async def scenario() -> None:
        result, events = await run_case(
            (response(FinishAction(summary="done")),),
            run=make_run(max_steps=1),
        )
        assert result.failure_code is ErrorCode.BUDGET_EXHAUSTED
        assert [event.type for event in events][-2:] == [
            "MODEL_RESPONDED",
            "RUN_FAILED",
        ]

    asyncio.run(scenario())


def test_request_approval_returns_waiting_run_without_executing_tool() -> None:
    async def scenario() -> None:
        executed: list[ToolCallAction] = []

        async def execute(action: ToolCallAction) -> ToolExecutionResult:
            executed.append(action)
            return await execute_tool(action)

        result, events = await run_case(
            (
                response(
                    RequestApprovalAction(
                        tool_name="run_tests",
                        arguments={"command": ["pytest", "-q"]},
                        reason="run tests",
                    )
                ),
            ),
            tool_executor=execute,
        )
        assert result.status is RunStatus.WAITING_APPROVAL
        assert result.pending_approval is not None
        assert events[-1].type == "APPROVAL_REQUESTED"
        assert executed == []

    asyncio.run(scenario())
```

每个测试必须断言：

- 最终 Run 状态。
- `failure_code` 或 `WAITING_APPROVAL`。
- 最后两个关键 Event type。
- 不应发生的工具调用没有发生。
- 所有 Event sequence 连续。

例如非法 Action:

```python
assert result.status is RunStatus.FAILED
assert result.failure_code is ErrorCode.ACTION_INVALID
assert [event.type for event in events][-2:] == ["ACTION_REJECTED", "RUN_FAILED"]
assert tool_calls == []
```

审批暂停:

```python
assert result.status is RunStatus.WAITING_APPROVAL
assert result.pending_approval is not None
assert events[-1].type == "APPROVAL_REQUESTED"
assert tool_calls == []
```

- [ ] **Step 2: 运行并确认失败**

```powershell
uv run pytest tests/component/runtime/test_agent_loop_control_flow.py -q
```

Expected: FAIL，尚未实现全部控制分支或错误码映射。

- [ ] **Step 3: 完成 Loop 控制分支**

实现并集中管理：

- `ActionParseError -> ACTION_INVALID`
- `CompletionValidation.passed=False -> COMPLETION_UNVERIFIED`
- Provider `Exception -> MODEL_ERROR`
- ToolExecutor `Exception -> TOOL_EXECUTION_FAILED`
- `made_progress=False -> record_no_progress()`
- `made_progress=True -> record_progress()`
- `StopPolicy` 返回的 `LoopStop -> FAILED`
- `RequestApprovalAction -> WAITING_APPROVAL + APPROVAL_REQUESTED`
- 所有失败都记 `RUN_FAILED`，错误文本使用固定摘要，不拼接异常原文。

异常处理只捕获 `Exception`，不捕获 `BaseException`、`KeyboardInterrupt` 或
`asyncio.CancelledError`。

- [ ] **Step 4: 运行控制路径与局部门禁**

```powershell
uv run pytest tests/component/runtime/test_agent_loop_control_flow.py -q
uv run ruff format --check src/repairpilot/runtime tests/component/runtime tests/support
uv run ruff check src/repairpilot/runtime tests/component/runtime tests/support
uv run ty check --python .venv --project . src/repairpilot/runtime
uv run pyright src/repairpilot/runtime tests/component/runtime tests/support
uv run lint-imports
```

Expected: 全部控制路径和架构门禁通过。

- [ ] **Step 5: 提交**

```powershell
git add src/repairpilot/runtime/loop.py tests/component/runtime/test_agent_loop_control_flow.py
git commit -m "feat(runtime): 完成停止错误与审批控制路径"
```

---

### Task 9: 全量门禁、CI 与阶段收口

**Files:**

- Modify: `.github/workflows/ci.yml`
- Modify: `README.md`
- Modify: `docs/engineering/progress.md`
- Create: `docs/stages/v1-03-mock-agent-loop.md`

**Interfaces:**

- Consumes: V1-03 全部实现
- Produces: Component 门禁、阶段报告和 `v1.03-mock-agent-loop` 标签

- [ ] **Step 1: 运行完整测试并记录真实数量**

```powershell
uv sync --all-groups
uv run ruff format --check .
uv run ruff check .
uv run ty check --python .venv --project . src
uv run pyright
uv run lint-imports
uv run pytest tests/unit tests/contract tests/component -q
git diff --check
```

Expected: 全部退出码为 0；记录 `pytest` 的真实通过数。

- [ ] **Step 2: 更新 CI**

CI 的测试命令改为：

```text
uv run pytest tests/unit tests/contract tests/component -q
```

CI 仍不要求网络、真实模型、Docker 或 PostgreSQL。

- [ ] **Step 3: 更新 README**

明确 V1-03 已支持：

- 确定性 Scripted Mock Provider。
- 严格 Action 解析。
- 最小上下文字符串构造。
- 单 Run Agent Loop 与 Event 顺序。
- Mock Tool 与完成验证注入。
- 预算、时间、无进展和错误停止。
- 审批暂停。

继续声明没有 Tool Registry、真实工具、Sandbox、Database、API Run 或 CLI Run。

- [ ] **Step 4: 更新进度**

`docs/engineering/progress.md`：

- V1-03 改为已完成并链接阶段报告。
- 测试基线写真实通过数量。
- 当前阶段改为等待用户阅读 V1-03 源码。
- 记录 Component 测试与 `tests/component` 门禁。
- 下一步改为等待用户确认 V1-04。

- [ ] **Step 5: 创建阶段报告**

`docs/stages/v1-03-mock-agent-loop.md` 必须记录：

- 标签 `v1.03-mock-agent-loop` 指向最终提交。
- 修改文件。
- 真实命令和结果。
- 已知局限。
- 与计划偏差。
- 源码阅读顺序。
- 5 个源码理解问题。
- 一个可手动破坏并观察失败的实验。

推荐实验：移除 `FinishAction` 的 `completion_validator` 检查，运行 completion component
测试，确认系统错误地允许未验证完成；随后恢复并重新通过。

- [ ] **Step 6: 最终门禁**

```powershell
uv sync --all-groups
uv run ruff format --check .
uv run ruff check .
uv run ty check --python .venv --project . src
uv run pyright
uv run lint-imports
uv run pytest tests/unit tests/contract tests/component -q
git diff --check
```

Expected: 全部退出码为 0，测试结果与阶段报告一致。

- [ ] **Step 7: 提交并打标签**

```powershell
git add .github README.md docs
git commit -m "docs(v1-03): 完成 Mock Agent Loop 阶段收口"
git tag v1.03-mock-agent-loop
```

验证：

```powershell
git status --short
git rev-parse v1.03-mock-agent-loop
git log --oneline -12
```

Expected: 工作区干净，标签指向阶段最终提交。

---

## 阶段验收清单

- [ ] ScriptedProvider 可确定性重放响应并记录请求。
- [ ] ActionParser 拒绝所有自由文本控制流。
- [ ] ContextBuilder 使用稳定顺序、Observation 上限和 24,000 字符边界。
- [ ] Tool Observation 能进入下一轮 Context。
- [ ] FINISH 只能通过 `CompletionValidator` 进入 COMPLETED。
- [ ] REQUEST_APPROVAL 停在 WAITING_APPROVAL。
- [ ] 非法 Action、模型错误、工具错误、预算和无进展都有稳定失败码。
- [ ] Event sequence 连续且 EventStore 冲突被发现。
- [ ] Unit、Contract、Component、Ruff、ty、Pyright、import-linter 全部通过。
- [ ] CI 包含 Component 测试。
- [ ] README、progress 和阶段报告更新。
- [ ] 工作区干净并创建 `v1.03-mock-agent-loop` 标签。
- [ ] 停止工作，不进入 V1-04。

## 计划自审结果

- Spec 覆盖：ActionParser、ContextBuilder、ScriptedProvider、StopPolicy、EventJournal、
  Loop 主路径、异常/审批路径、Component 门禁和阶段收口均有对应任务。
- 类型一致性：`ToolExecutionResult`、`CompletionValidation`、`LoopStop`、
  `EventJournal.append`、`AgentLoop.run` 的签名在跨任务引用中一致。
- 范围检查：未包含 Tool Registry、真实工具、Sandbox、Compaction、数据库、API 或 CLI。
