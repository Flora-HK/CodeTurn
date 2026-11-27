# RepairPilot V1-02 Domain 与协议 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 建立 V1 后续 Runtime、Tool、Workspace、Context、Event 和 Checkpoint
共同依赖的冻结领域契约与最小 Port Protocol。

**Architecture:** Domain 使用严格冻结的 Pydantic 2 模型和纯转换函数；Action、Event
使用判别联合；四个 Port 使用 `typing.Protocol`，只依赖 Domain 类型，不实现 Adapter。
本计划不增加数据库、Docker、Agent Loop、Tool Registry、API Run 或外部 I/O。

**Tech Stack:** Python 3.14、Pydantic 2、pytest、Ruff、ty、Pyright、
import-linter、uv。

**Spec:**

- `docs/superpowers/specs/2026-11-27-v1-02-domain-protocols-design.md`
- `docs/versions/v1/requirements.md`
- `docs/versions/v1/domain-model.md`
- `docs/engineering/agent-protocol.md`
- `docs/engineering/architecture.md`
- `docs/engineering/testing-and-evaluation.md`

## Global Constraints

- 只实现 V1-02，不进入 V1-03 或后续版本能力。
- 使用 `E:\Projects\repairpilot\.venv`，所有 Python 命令通过 `uv run`。
- Domain 与 Ports 不导入 FastAPI、SQLAlchemy、SQLModel、Docker、httpx 或上层模块。
- Domain 不执行 I/O，工厂不隐式调用 `uuid4()` 或 `datetime.now()`。
- 所有 Domain 模型冻结、禁止未知字段，并显式限制文本和 JSON 大小。
- 所有 Action、Event 和 Checkpoint 携带固定 Schema 版本。
- 不使用可变领域实体；状态转换返回新快照。
- 每个任务先写失败测试并确认失败原因，再写最小实现。
- 每个任务结束运行局部门禁并创建清晰提交。
- 不复制第三方源代码；如需复用，立即停止并先更新许可证流程。
- 不启动子代理，沿用用户当前的 inline 执行要求。
- 不直接修改 `main`，不 push，不使用 `reset --hard` 或丢弃已有改动。

## File Map

### Domain

- `src/repairpilot/domain/base.py`：冻结基类、UTC 时间和 JSON 边界。
- `src/repairpilot/domain/enums.py`：稳定领域枚举。
- `src/repairpilot/domain/errors.py`：领域异常和稳定错误码。
- `src/repairpilot/domain/budgets.py`：预算上限、消耗快照和校验。
- `src/repairpilot/domain/model.py`：模型中立的消息与请求/响应。
- `src/repairpilot/domain/workspace.py`：Workspace 参数、引用和状态转换。
- `src/repairpilot/domain/artifacts.py`：Artifact 引用。
- `src/repairpilot/domain/tooling.py`：Tool Call、Observation 和命令结果。
- `src/repairpilot/domain/actions.py`：Action 判别联合。
- `src/repairpilot/domain/run.py`：Run 聚合和状态函数。
- `src/repairpilot/domain/events.py`：Event 容器、payload 和判别联合。
- `src/repairpilot/domain/checkpoint.py`：Checkpoint 和恢复前校验。

### Ports

- `src/repairpilot/ports/model_provider.py`
- `src/repairpilot/ports/workspace.py`
- `src/repairpilot/ports/sandbox.py`
- `src/repairpilot/ports/event_store.py`

### Contract and architecture

- `tests/unit/domain/**`
- `tests/contract/ports/test_protocol_conformance.py`
- `tests/contract/schemas/**`
- `tests/contract/test_schema_snapshots.py`
- `tests/contract/schema_adapters.py`
- `tests/contract/update_schema_snapshots.py`
- `pyproject.toml`

---

### Task 1: Domain 基类、枚举与错误契约

**Files:**

- Create: `src/repairpilot/domain/base.py`
- Create: `src/repairpilot/domain/enums.py`
- Create: `src/repairpilot/domain/errors.py`
- Test: `tests/unit/domain/test_base.py`
- Test: `tests/unit/domain/test_errors.py`

**Interfaces:**

- Produces: `DomainModel`
- Produces: `UtcDateTime`
- Produces: `BoundedJsonObject`
- Produces: `AgentProtocolVersion`
- Produces: `CheckpointSchemaVersion`
- Produces: `ErrorCode` 与领域异常类
- Produces: `RunStatus`、`WorkspaceState` 等稳定枚举

- [ ] **Step 1: 写 Domain 基类失败测试**

```python
# tests/unit/domain/test_base.py
from datetime import UTC, datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from repairpilot.domain.base import BoundedJsonObject, DomainModel, UtcDateTime


class ExampleModel(DomainModel):
    created_at: UtcDateTime


class JsonExample(DomainModel):
    value: BoundedJsonObject


def test_domain_model_rejects_unknown_fields() -> None:
    with pytest.raises(ValidationError):
        ExampleModel(created_at=datetime(2026, 11, 27, tzinfo=UTC), extra=True)


def test_domain_model_is_frozen() -> None:
    model = ExampleModel(created_at=datetime(2026, 11, 27, tzinfo=UTC))
    with pytest.raises(ValidationError):
        model.created_at = datetime(2026, 11, 28, tzinfo=UTC)


def test_utc_datetime_is_normalized() -> None:
    source = datetime(2026, 11, 27, 20, tzinfo=timezone(timedelta(hours=8)))
    model = ExampleModel(created_at=source)
    assert model.created_at == datetime(2026, 11, 27, 12, tzinfo=UTC)


def test_naive_datetime_is_rejected() -> None:
    with pytest.raises(ValidationError):
        ExampleModel(created_at=datetime(2026, 11, 27, 12))


def test_json_object_larger_than_64_kib_is_rejected() -> None:
    with pytest.raises(ValidationError):
        JsonExample(value={"content": "x" * 65_536})
```

- [ ] **Step 2: 写错误与枚举失败测试**

```python
# tests/unit/domain/test_errors.py
import pytest

from repairpilot.domain.enums import EventType, RunStatus, WorkspaceState
from repairpilot.domain.errors import (
    BudgetExhausted,
    ErrorCode,
    InvalidTransition,
)


def test_domain_errors_expose_stable_codes() -> None:
    with pytest.raises(BudgetExhausted) as exhausted:
        raise BudgetExhausted("max_tool_calls reached")
    with pytest.raises(InvalidTransition) as transition:
        raise InvalidTransition("COMPLETED cannot transition to RUNNING")

    assert exhausted.value.code is ErrorCode.BUDGET_EXHAUSTED
    assert transition.value.code is ErrorCode.INVALID_TRANSITION


def test_contract_enum_values_are_stable() -> None:
    assert {status.value for status in RunStatus} == {
        "CREATED",
        "RUNNING",
        "WAITING_APPROVAL",
        "COMPLETED",
        "FAILED",
        "CANCELLED",
    }
    assert {state.value for state in WorkspaceState} == {
        "CREATING",
        "READY",
        "STOPPING",
        "DESTROYED",
        "FAILED",
    }
    assert EventType.RUN_CREATED.value == "RUN_CREATED"
```

- [ ] **Step 3: 运行测试并确认失败**

Run:

```powershell
uv run pytest tests/unit/domain/test_base.py tests/unit/domain/test_errors.py -q
```

Expected: FAIL，`repairpilot.domain.base` 不存在。

- [ ] **Step 4: 实现冻结基类**

```python
# src/repairpilot/domain/base.py
import json
from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    JsonValue,
)

AgentProtocolVersion = Literal["agent-protocol-v1"]
CheckpointSchemaVersion = Literal["checkpoint-v1"]

MAX_JSON_OBJECT_BYTES = 64 * 1024


def normalize_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("datetime must be timezone-aware")
    return value.astimezone(UTC)


def validate_json_object(value: dict[str, JsonValue]) -> dict[str, JsonValue]:
    encoded = json.dumps(
        value,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    if len(encoded) > MAX_JSON_OBJECT_BYTES:
        raise ValueError(f"JSON object exceeds {MAX_JSON_OBJECT_BYTES} bytes")
    return dict(value)


UtcDateTime = Annotated[AwareDatetime, AfterValidator(normalize_utc)]
BoundedJsonObject = Annotated[
    dict[str, JsonValue],
    AfterValidator(validate_json_object),
]


class DomainModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        validate_default=True,
    )
```

- [ ] **Step 5: 实现枚举和稳定错误**

```python
# src/repairpilot/domain/enums.py
from enum import StrEnum


class RunStatus(StrEnum):
    CREATED = "CREATED"
    RUNNING = "RUNNING"
    WAITING_APPROVAL = "WAITING_APPROVAL"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class WorkspaceKind(StrEnum):
    LOCAL_TEMP = "LOCAL_TEMP"
    DOCKER = "DOCKER"


class WorkspaceState(StrEnum):
    CREATING = "CREATING"
    READY = "READY"
    STOPPING = "STOPPING"
    DESTROYED = "DESTROYED"
    FAILED = "FAILED"


class ToolCallStatus(StrEnum):
    REQUESTED = "REQUESTED"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    DENIED = "DENIED"


class TestStatus(StrEnum):
    UNKNOWN = "UNKNOWN"
    PASSED = "PASSED"
    FAILED = "FAILED"


class ArtifactKind(StrEnum):
    TOOL_OUTPUT = "TOOL_OUTPUT"
    TEST_LOG = "TEST_LOG"
    PATCH = "PATCH"
    DIFF = "DIFF"
    SUMMARY = "SUMMARY"


class PolicyDecision(StrEnum):
    ALLOW = "ALLOW"
    ASK = "ASK"
    DENY = "DENY"


class AcceptanceKind(StrEnum):
    TESTED = "TESTED"
    NON_TEST = "NON_TEST"


class MessageRole(StrEnum):
    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"
    TOOL = "tool"


class EventType(StrEnum):
    RUN_CREATED = "RUN_CREATED"
    RUN_STARTED = "RUN_STARTED"
    MODEL_REQUESTED = "MODEL_REQUESTED"
    MODEL_RESPONDED = "MODEL_RESPONDED"
    ACTION_PARSED = "ACTION_PARSED"
    ACTION_REJECTED = "ACTION_REJECTED"
    POLICY_DECIDED = "POLICY_DECIDED"
    APPROVAL_REQUESTED = "APPROVAL_REQUESTED"
    APPROVAL_GRANTED = "APPROVAL_GRANTED"
    APPROVAL_DENIED = "APPROVAL_DENIED"
    TOOL_STARTED = "TOOL_STARTED"
    TOOL_FINISHED = "TOOL_FINISHED"
    TOOL_FAILED = "TOOL_FAILED"
    OBSERVATION_RECORDED = "OBSERVATION_RECORDED"
    CONTEXT_COMPACTION_STARTED = "CONTEXT_COMPACTION_STARTED"
    CONTEXT_COMPACTED = "CONTEXT_COMPACTED"
    CHECKPOINT_SAVED = "CHECKPOINT_SAVED"
    RUN_RESUMED = "RUN_RESUMED"
    RUN_COMPLETED = "RUN_COMPLETED"
    RUN_FAILED = "RUN_FAILED"
    RUN_CANCELLED = "RUN_CANCELLED"
```

```python
# src/repairpilot/domain/errors.py
from enum import StrEnum
from typing import ClassVar


class ErrorCode(StrEnum):
    DOMAIN_VALIDATION_ERROR = "DOMAIN_VALIDATION_ERROR"
    INVALID_TRANSITION = "INVALID_TRANSITION"
    BUDGET_EXHAUSTED = "BUDGET_EXHAUSTED"
    CHECKPOINT_INVALID = "CHECKPOINT_INVALID"
    EVENT_SEQUENCE_CONFLICT = "EVENT_SEQUENCE_CONFLICT"
    WORKSPACE_ESCAPE = "WORKSPACE_ESCAPE"


class DomainError(Exception):
    code: ClassVar[ErrorCode] = ErrorCode.DOMAIN_VALIDATION_ERROR

    def __init__(self, message: str) -> None:
        self.message = message
        super().__init__(message)


class DomainValidationError(DomainError):
    pass


class InvalidTransition(DomainError):
    code = ErrorCode.INVALID_TRANSITION


class BudgetExhausted(DomainError):
    code = ErrorCode.BUDGET_EXHAUSTED


class CheckpointInvalid(DomainError):
    code = ErrorCode.CHECKPOINT_INVALID


class EventSequenceConflict(DomainError):
    code = ErrorCode.EVENT_SEQUENCE_CONFLICT


class WorkspaceEscape(DomainError):
    code = ErrorCode.WORKSPACE_ESCAPE
```

- [ ] **Step 6: 运行测试与局部门禁**

```powershell
uv run pytest tests/unit/domain/test_base.py tests/unit/domain/test_errors.py -q
uv run ruff format --check src/repairpilot/domain tests/unit/domain
uv run ruff check src/repairpilot/domain tests/unit/domain
uv run ty check --python .venv --project . src/repairpilot/domain
uv run pyright src/repairpilot/domain tests/unit/domain
```

Expected: 全部退出码为 0。

- [ ] **Step 7: 提交**

```powershell
git add src/repairpilot/domain tests/unit/domain
git commit -m "feat(domain): 建立严格领域基类与稳定错误契约" -m "增加冻结 Pydantic 基类、UTC 与 JSON 边界、领域枚举和稳定错误码。"
```

---

### Task 2: 预算上限与单调消耗

**Files:**

- Create: `src/repairpilot/domain/budgets.py`
- Test: `tests/unit/domain/test_budgets.py`

**Interfaces:**

- Consumes: `DomainModel`、`BudgetExhausted`
- Produces: `RunBudget`
- Produces: `BudgetUsage`
- Produces: `BudgetDelta`
- Produces: `consume_budget(budget, usage, delta) -> BudgetUsage`

- [ ] **Step 1: 写预算失败测试**

```python
# tests/unit/domain/test_budgets.py
from decimal import Decimal

import pytest
from pydantic import ValidationError

from repairpilot.domain.budgets import (
    BudgetDelta,
    BudgetUsage,
    RunBudget,
    consume_budget,
)
from repairpilot.domain.errors import BudgetExhausted, ErrorCode


def make_budget(*, max_steps: int = 10, max_tool_calls: int = 10) -> RunBudget:
    return RunBudget(
        max_steps=max_steps,
        max_tool_calls=max_tool_calls,
        max_input_tokens=1_000,
        max_output_tokens=500,
        max_cost_usd=Decimal("1.00"),
        max_wall_time_seconds=600,
        no_progress_limit=3,
    )


def test_budget_usage_can_increase_within_limits() -> None:
    usage = consume_budget(
        make_budget(),
        BudgetUsage(),
        BudgetDelta(steps=1, tool_calls=2, input_tokens=100),
    )
    assert usage.steps_completed == 1
    assert usage.tool_calls_completed == 2
    assert usage.input_tokens == 100


def test_reaching_hard_budget_raises_stable_error() -> None:
    with pytest.raises(BudgetExhausted) as caught:
        consume_budget(
            make_budget(max_steps=1),
            BudgetUsage(),
            BudgetDelta(steps=1),
        )
    assert caught.value.code is ErrorCode.BUDGET_EXHAUSTED


def test_negative_budget_delta_is_rejected() -> None:
    with pytest.raises(ValidationError):
        BudgetDelta(tool_calls=-1)
```

- [ ] **Step 2: 运行并确认失败**

```powershell
uv run pytest tests/unit/domain/test_budgets.py -q
```

Expected: FAIL，`repairpilot.domain.budgets` 不存在。

- [ ] **Step 3: 实现预算模型**

```python
# src/repairpilot/domain/budgets.py
from decimal import Decimal

from pydantic import Field

from repairpilot.domain.base import DomainModel
from repairpilot.domain.errors import BudgetExhausted


class RunBudget(DomainModel):
    max_steps: int = Field(gt=0)
    max_tool_calls: int = Field(gt=0)
    max_input_tokens: int = Field(gt=0)
    max_output_tokens: int = Field(gt=0)
    max_cost_usd: Decimal = Field(ge=0)
    max_wall_time_seconds: int = Field(gt=0)
    no_progress_limit: int = Field(gt=0)


class BudgetUsage(DomainModel):
    steps_completed: int = Field(default=0, ge=0)
    tool_calls_completed: int = Field(default=0, ge=0)
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    cost_usd: Decimal = Field(default=Decimal("0"), ge=0)
    elapsed_seconds: int = Field(default=0, ge=0)


class BudgetDelta(DomainModel):
    steps: int = Field(default=0, ge=0)
    tool_calls: int = Field(default=0, ge=0)
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    cost_usd: Decimal = Field(default=Decimal("0"), ge=0)
    elapsed_seconds: int = Field(default=0, ge=0)


def consume_budget(
    budget: RunBudget,
    usage: BudgetUsage,
    delta: BudgetDelta,
) -> BudgetUsage:
    updated = BudgetUsage(
        steps_completed=usage.steps_completed + delta.steps,
        tool_calls_completed=usage.tool_calls_completed + delta.tool_calls,
        input_tokens=usage.input_tokens + delta.input_tokens,
        output_tokens=usage.output_tokens + delta.output_tokens,
        cost_usd=usage.cost_usd + delta.cost_usd,
        elapsed_seconds=usage.elapsed_seconds + delta.elapsed_seconds,
    )

    limits = (
        (updated.steps_completed, budget.max_steps, "max_steps"),
        (updated.tool_calls_completed, budget.max_tool_calls, "max_tool_calls"),
        (updated.input_tokens, budget.max_input_tokens, "max_input_tokens"),
        (updated.output_tokens, budget.max_output_tokens, "max_output_tokens"),
        (updated.cost_usd, budget.max_cost_usd, "max_cost_usd"),
        (updated.elapsed_seconds, budget.max_wall_time_seconds, "max_wall_time_seconds"),
    )
    for current, limit, name in limits:
        if current >= limit:
            raise BudgetExhausted(f"{name} reached")
    return updated
```

- [ ] **Step 4: 运行测试与局部门禁**

```powershell
uv run pytest tests/unit/domain/test_budgets.py -q
uv run ruff format --check src/repairpilot/domain tests/unit/domain
uv run ruff check src/repairpilot/domain tests/unit/domain
uv run ty check --python .venv --project . src/repairpilot/domain
uv run pyright src/repairpilot/domain tests/unit/domain
```

Expected: 全部退出码为 0。

- [ ] **Step 5: 提交**

```powershell
git add src/repairpilot/domain/budgets.py tests/unit/domain/test_budgets.py
git commit -m "feat(domain): 增加单调预算消耗与硬上限校验" -m "定义 RunBudget、BudgetUsage、BudgetDelta，并在 Step、工具、Token、成本或时间达到上限时返回稳定错误。"
```

---

### Task 3: 模型、Workspace、Artifact 与工具结果 DTO

**Files:**

- Create: `src/repairpilot/domain/model.py`
- Create: `src/repairpilot/domain/workspace.py`
- Create: `src/repairpilot/domain/artifacts.py`
- Create: `src/repairpilot/domain/tooling.py`
- Test: `tests/unit/domain/test_model_contracts.py`
- Test: `tests/unit/domain/test_workspace.py`
- Test: `tests/unit/domain/test_tooling.py`

**Interfaces:**

- Consumes: `DomainModel`、`UtcDateTime`、`BoundedJsonObject`
- Produces: `ModelMessage`、`ModelRequest`、`ModelResponse`
- Produces: `WorkspaceSpec`、`WorkspaceRef`、`transition_workspace()`
- Produces: `ArtifactRef`
- Produces: `ToolCall`、`Observation`、`CommandResult`、`arguments_digest()`

- [ ] **Step 1: 写模型、Workspace 和工具结果失败测试**

```python
# tests/unit/domain/test_model_contracts.py
from decimal import Decimal

import pytest
from pydantic import ValidationError

from repairpilot.domain.enums import MessageRole
from repairpilot.domain.model import ModelMessage, ModelRequest, ModelResponse


def test_model_request_rejects_empty_messages() -> None:
    with pytest.raises(ValidationError):
        ModelRequest(messages=(), max_output_tokens=100)


def test_model_response_preserves_usage() -> None:
    response = ModelResponse(
        content='{"type":"FINISH"}',
        input_tokens=10,
        output_tokens=5,
        cost_usd=Decimal("0.01"),
    )
    assert response.output_tokens == 5
    assert response.cost_usd == Decimal("0.01")


def test_model_message_role_is_controlled() -> None:
    message = ModelMessage(role=MessageRole.USER, content="fix the test")
    assert message.role is MessageRole.USER
```

```python
# tests/unit/domain/test_workspace.py
from datetime import UTC, datetime
from uuid import UUID

import pytest

from repairpilot.domain.enums import WorkspaceKind, WorkspaceState
from repairpilot.domain.errors import InvalidTransition
from repairpilot.domain.workspace import WorkspaceRef, transition_workspace


def make_workspace(state: WorkspaceState = WorkspaceState.CREATING) -> WorkspaceRef:
    return WorkspaceRef(
        workspace_id=UUID("00000000-0000-4000-8000-000000000001"),
        kind=WorkspaceKind.DOCKER,
        state=state,
        base_commit="abc123",
        created_at=datetime(2026, 11, 27, tzinfo=UTC),
    )


def test_workspace_follows_declared_lifecycle() -> None:
    ready = transition_workspace(make_workspace(), WorkspaceState.READY)
    stopping = transition_workspace(ready, WorkspaceState.STOPPING)
    destroyed = transition_workspace(stopping, WorkspaceState.DESTROYED)
    assert destroyed.state is WorkspaceState.DESTROYED


def test_destroyed_workspace_cannot_become_ready() -> None:
    workspace = make_workspace(WorkspaceState.DESTROYED)
    with pytest.raises(InvalidTransition):
        transition_workspace(workspace, WorkspaceState.READY)
```

```python
# tests/unit/domain/test_tooling.py
from datetime import UTC, datetime
from uuid import UUID

import pytest
from pydantic import ValidationError

from repairpilot.domain.artifacts import ArtifactRef
from repairpilot.domain.enums import ArtifactKind, ToolCallStatus
from repairpilot.domain.tooling import (
    CommandResult,
    Observation,
    ToolCall,
    arguments_digest,
)


def test_artifact_sha256_must_be_lowercase_hex() -> None:
    with pytest.raises(ValidationError):
        ArtifactRef(
            artifact_id=UUID("00000000-0000-4000-8000-000000000002"),
            run_id=UUID("00000000-0000-4000-8000-000000000001"),
            kind=ArtifactKind.TEST_LOG,
            media_type="text/plain",
            size_bytes=10,
            sha256="NOT-A-SHA",
            storage_ref="artifacts/one",
            created_at=datetime(2026, 11, 27, tzinfo=UTC),
        )


def test_arguments_digest_is_order_independent() -> None:
    first = arguments_digest({"b": 2, "a": 1})
    second = arguments_digest({"a": 1, "b": 2})
    assert first == second
    assert len(first) == 64


def test_observation_has_bounded_structured_result() -> None:
    observation = Observation(
        status=ToolCallStatus.SUCCEEDED,
        summary="2 tests passed",
        structured_data={"passed": 2},
    )
    assert observation.truncated is False


def test_tool_call_finish_cannot_precede_start() -> None:
    earlier = datetime(2026, 11, 27, 12, tzinfo=UTC)
    later = datetime(2026, 11, 27, 13, tzinfo=UTC)
    with pytest.raises(ValidationError):
        ToolCall(
            tool_call_id=UUID("00000000-0000-4000-8000-000000000003"),
            tool_name="run_tests",
            arguments_digest="0" * 64,
            status=ToolCallStatus.SUCCEEDED,
            started_at=later,
            finished_at=earlier,
        )


def test_command_result_is_parameterized_output_summary() -> None:
    result = CommandResult(
        exit_code=1,
        timed_out=False,
        duration_ms=120,
        stdout_summary="1 failed",
    )
    assert result.exit_code == 1
```

- [ ] **Step 2: 运行并确认失败**

```powershell
uv run pytest tests/unit/domain/test_model_contracts.py tests/unit/domain/test_workspace.py tests/unit/domain/test_tooling.py -q
```

Expected: FAIL，对应 Domain 模块不存在。

- [ ] **Step 3: 实现模型与 Workspace**

```python
# src/repairpilot/domain/model.py
from decimal import Decimal

from pydantic import Field

from repairpilot.domain.base import DomainModel
from repairpilot.domain.enums import MessageRole


class ModelMessage(DomainModel):
    role: MessageRole
    content: str = Field(min_length=1, max_length=200_000)
    name: str | None = Field(default=None, min_length=1, max_length=128)


class ModelRequest(DomainModel):
    messages: tuple[ModelMessage, ...] = Field(min_length=1, max_length=200)
    max_output_tokens: int = Field(gt=0)
    temperature: float | None = Field(default=None, ge=0, le=2)


class ModelResponse(DomainModel):
    content: str = Field(max_length=200_000)
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    cost_usd: Decimal | None = Field(default=None, ge=0)
```

```python
# src/repairpilot/domain/workspace.py
from typing import Annotated
from uuid import UUID

from pydantic import Field

from repairpilot.domain.base import DomainModel, UtcDateTime
from repairpilot.domain.enums import WorkspaceKind, WorkspaceState
from repairpilot.domain.errors import InvalidTransition

PathValue = Annotated[str, Field(min_length=1, max_length=1_024)]


class WorkspaceSpec(DomainModel):
    repo_ref: str = Field(min_length=1, max_length=1_024)
    base_commit: str | None = Field(default=None, max_length=128)
    allowed_paths: tuple[PathValue, ...] = Field(default=(), max_length=1_000)


class WorkspaceRef(DomainModel):
    workspace_id: UUID
    kind: WorkspaceKind
    state: WorkspaceState
    base_commit: str | None = Field(default=None, max_length=128)
    created_at: UtcDateTime


WORKSPACE_TRANSITIONS: dict[WorkspaceState, frozenset[WorkspaceState]] = {
    WorkspaceState.CREATING: frozenset({WorkspaceState.READY}),
    WorkspaceState.READY: frozenset({WorkspaceState.STOPPING}),
    WorkspaceState.STOPPING: frozenset({WorkspaceState.DESTROYED, WorkspaceState.FAILED}),
    WorkspaceState.DESTROYED: frozenset(),
    WorkspaceState.FAILED: frozenset(),
}


def transition_workspace(
    workspace: WorkspaceRef,
    target: WorkspaceState,
) -> WorkspaceRef:
    if target not in WORKSPACE_TRANSITIONS[workspace.state]:
        raise InvalidTransition(f"workspace cannot transition from {workspace.state} to {target}")
    return workspace.model_copy(update={"state": target})
```

- [ ] **Step 4: 实现 Artifact、Observation 与 Tool Call**

```python
# src/repairpilot/domain/artifacts.py
from uuid import UUID

from pydantic import Field

from repairpilot.domain.base import DomainModel, UtcDateTime
from repairpilot.domain.enums import ArtifactKind


class ArtifactRef(DomainModel):
    artifact_id: UUID
    run_id: UUID
    kind: ArtifactKind
    media_type: str = Field(min_length=1, max_length=255)
    size_bytes: int = Field(ge=0)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    storage_ref: str = Field(min_length=1, max_length=1_024)
    created_at: UtcDateTime
```

```python
# src/repairpilot/domain/tooling.py
import hashlib
import json
from typing import Annotated
from uuid import UUID

from pydantic import Field, JsonValue, model_validator

from repairpilot.domain.base import BoundedJsonObject, DomainModel, UtcDateTime
from repairpilot.domain.enums import ToolCallStatus
from repairpilot.domain.errors import ErrorCode

ArgumentsDigest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


def arguments_digest(arguments: dict[str, JsonValue]) -> str:
    canonical = json.dumps(
        arguments,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


class Observation(DomainModel):
    status: ToolCallStatus
    summary: str = Field(min_length=1, max_length=8_000)
    structured_data: BoundedJsonObject = Field(default_factory=dict)
    artifact_refs: tuple[UUID, ...] = Field(default=(), max_length=256)
    truncated: bool = False
    error_code: ErrorCode | None = None
    duration_ms: int = Field(default=0, ge=0)


class ToolCall(DomainModel):
    tool_call_id: UUID
    tool_name: str = Field(min_length=1, max_length=128)
    arguments_digest: ArgumentsDigest
    status: ToolCallStatus
    started_at: UtcDateTime | None = None
    finished_at: UtcDateTime | None = None
    error_code: ErrorCode | None = None
    artifact_ids: tuple[UUID, ...] = Field(default=(), max_length=256)

    @model_validator(mode="after")
    def validate_time_order(self) -> ToolCall:
        if (
            self.started_at is not None
            and self.finished_at is not None
            and self.finished_at < self.started_at
        ):
            raise ValueError("finished_at cannot precede started_at")
        return self


class CommandResult(DomainModel):
    exit_code: int
    timed_out: bool
    duration_ms: int = Field(ge=0)
    stdout_summary: str = Field(default="", max_length=8_000)
    stderr_summary: str = Field(default="", max_length=8_000)
    truncated: bool = False
    stdout_artifact_id: UUID | None = None
    stderr_artifact_id: UUID | None = None
```

- [ ] **Step 5: 运行测试与局部门禁**

```powershell
uv run pytest tests/unit/domain/test_model_contracts.py tests/unit/domain/test_workspace.py tests/unit/domain/test_tooling.py -q
uv run ruff format --check src/repairpilot/domain tests/unit/domain
uv run ruff check src/repairpilot/domain tests/unit/domain
uv run ty check --python .venv --project . src/repairpilot/domain
uv run pyright src/repairpilot/domain tests/unit/domain
```

Expected: 全部退出码为 0。若 Ruff 对 forward annotation 报 `UP037`，去掉字符串引号后重跑。

- [ ] **Step 6: 提交**

```powershell
git add src/repairpilot/domain tests/unit/domain
git commit -m "feat(domain): 增加模型、工作区与工具结果契约" -m "落实模型中立的请求响应、Workspace 生命周期、Artifact 引用、Observation、ToolCall 和命令结果，并为文本、路径和结构化数据设置边界。"
```

---

### Task 4: Action 判别联合

**Files:**

- Create: `src/repairpilot/domain/actions.py`
- Test: `tests/unit/domain/test_actions.py`

**Interfaces:**

- Consumes: `DomainModel`、`BoundedJsonObject`、`arguments_digest()`
- Produces: `ToolCallAction`、`RequestApprovalAction`、`FinishAction`
- Produces: `AgentAction`
- Produces: `ActionAdapter`

- [ ] **Step 1: 写 Action 失败测试**

```python
# tests/unit/domain/test_actions.py
import pytest
from pydantic import ValidationError

from repairpilot.domain.actions import ActionAdapter, FinishAction, ToolCallAction


def test_action_discriminator_parses_finish() -> None:
    action = ActionAdapter.validate_python(
        {
            "type": "FINISH",
            "schema_version": "agent-protocol-v1",
            "summary": "tests pass",
            "expected_status": "COMPLETED",
        }
    )
    assert isinstance(action, FinishAction)


def test_tool_call_requires_bounded_json_arguments() -> None:
    action = ToolCallAction(
        tool_name="read_file",
        arguments={"path": "src/example.py"},
        reason="inspect failing implementation",
    )
    assert action.arguments == {"path": "src/example.py"}


def test_unknown_action_type_is_rejected() -> None:
    with pytest.raises(ValidationError):
        ActionAdapter.validate_python({"type": "SHELL"})


def test_finish_only_accepts_completed_status() -> None:
    with pytest.raises(ValidationError):
        FinishAction(summary="done", expected_status="FAILED")
```

- [ ] **Step 2: 运行并确认失败**

```powershell
uv run pytest tests/unit/domain/test_actions.py -q
```

Expected: FAIL，`repairpilot.domain.actions` 不存在。

- [ ] **Step 3: 实现 Action**

```python
# src/repairpilot/domain/actions.py
from typing import Annotated, Literal

from pydantic import Field, TypeAdapter

from repairpilot.domain.base import AgentProtocolVersion, BoundedJsonObject, DomainModel


class ToolCallAction(DomainModel):
    type: Literal["TOOL_CALL"] = "TOOL_CALL"
    schema_version: AgentProtocolVersion = "agent-protocol-v1"
    tool_name: str = Field(min_length=1, max_length=128)
    arguments: BoundedJsonObject
    reason: str = Field(min_length=1, max_length=8_000)


class RequestApprovalAction(DomainModel):
    type: Literal["REQUEST_APPROVAL"] = "REQUEST_APPROVAL"
    schema_version: AgentProtocolVersion = "agent-protocol-v1"
    tool_name: str = Field(min_length=1, max_length=128)
    arguments: BoundedJsonObject
    reason: str = Field(min_length=1, max_length=8_000)


class FinishAction(DomainModel):
    type: Literal["FINISH"] = "FINISH"
    schema_version: AgentProtocolVersion = "agent-protocol-v1"
    summary: str = Field(min_length=1, max_length=8_000)
    expected_status: Literal["COMPLETED"] = "COMPLETED"


AgentAction = Annotated[
    ToolCallAction | RequestApprovalAction | FinishAction,
    Field(discriminator="type"),
]
ActionAdapter = TypeAdapter(AgentAction)
```

- [ ] **Step 4: 运行测试与局部门禁**

```powershell
uv run pytest tests/unit/domain/test_actions.py -q
uv run ruff format --check src/repairpilot/domain tests/unit/domain
uv run ruff check src/repairpilot/domain tests/unit/domain
uv run ty check --python .venv --project . src/repairpilot/domain
uv run pyright src/repairpilot/domain tests/unit/domain
```

Expected: 全部退出码为 0。

- [ ] **Step 5: 提交**

```powershell
git add src/repairpilot/domain/actions.py tests/unit/domain/test_actions.py
git commit -m "feat(domain): 增加强类型 Action 判别联合" -m "定义 TOOL_CALL、REQUEST_APPROVAL、FINISH 三种 Action，并统一携带协议版本和受控 JSON 参数。"
```

---

### Task 5: Run 聚合与状态转换

**Files:**

- Create: `src/repairpilot/domain/run.py`
- Test: `tests/unit/domain/test_run.py`

**Interfaces:**

- Consumes: `RunBudget`、`BudgetUsage`、`WorkspaceRef`、`ErrorCode`
- Produces: `RunSpec`、`ApprovalRequest`、`RunOutcome`、`AgentRun`
- Produces: `new_run()`、`transition_run()`
- Produces: `record_progress()`、`record_no_progress()`

- [ ] **Step 1: 写 Run 失败测试**

```python
# tests/unit/domain/test_run.py
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID

import pytest

from repairpilot.domain.budgets import RunBudget
from repairpilot.domain.enums import (
    AcceptanceKind,
    RunStatus,
    WorkspaceKind,
    WorkspaceState,
)
from repairpilot.domain.enums import TestStatus as RunTestStatus
from repairpilot.domain.errors import ErrorCode, InvalidTransition
from repairpilot.domain.run import (
    AgentRun,
    ApprovalRequest,
    RunOutcome,
    RunSpec,
    new_run,
    record_no_progress,
    record_progress,
    transition_run,
)
from repairpilot.domain.workspace import WorkspaceRef

NOW = datetime(2026, 11, 27, 12, tzinfo=UTC)
RUN_ID = UUID("00000000-0000-4000-8000-000000000010")


def make_run() -> AgentRun:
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
            max_steps=5,
            max_tool_calls=10,
            max_input_tokens=10_000,
            max_output_tokens=2_000,
            max_cost_usd=Decimal("0.10"),
            max_wall_time_seconds=300,
            no_progress_limit=2,
        ),
        workspace_ref=WorkspaceRef(
            workspace_id=UUID("00000000-0000-4000-8000-000000000011"),
            kind=WorkspaceKind.DOCKER,
            state=WorkspaceState.READY,
            base_commit="abc123",
            created_at=NOW,
        ),
        created_at=NOW,
    )


def test_new_run_is_created_deterministically() -> None:
    run = make_run()
    assert run.status is RunStatus.CREATED
    assert run.current_step == 0
    assert run.version == 1


def test_run_completes_with_passed_test_evidence() -> None:
    running = transition_run(
        make_run(),
        RunStatus.RUNNING,
        at=NOW + timedelta(seconds=1),
        expected_version=1,
    )
    completed = transition_run(
        running,
        RunStatus.COMPLETED,
        at=NOW + timedelta(seconds=2),
        expected_version=2,
        outcome=RunOutcome(
            summary="all tests passed",
            acceptance_kind=AcceptanceKind.TESTED,
            test_status=RunTestStatus.PASSED,
        ),
    )
    assert completed.status is RunStatus.COMPLETED
    assert completed.completed_at == NOW + timedelta(seconds=2)


def test_stale_version_is_rejected() -> None:
    with pytest.raises(InvalidTransition):
        transition_run(
            make_run(),
            RunStatus.RUNNING,
            at=NOW,
            expected_version=2,
        )


def test_completed_requires_passed_test_or_non_test_acceptance() -> None:
    running = transition_run(
        make_run(),
        RunStatus.RUNNING,
        at=NOW,
        expected_version=1,
    )
    with pytest.raises(InvalidTransition):
        transition_run(
            running,
            RunStatus.COMPLETED,
            at=NOW,
            expected_version=2,
            outcome=RunOutcome(
                summary="not verified",
                acceptance_kind=AcceptanceKind.TESTED,
                test_status=RunTestStatus.FAILED,
            ),
        )


def test_waiting_approval_requires_and_clears_pending_request() -> None:
    running = transition_run(
        make_run(),
        RunStatus.RUNNING,
        at=NOW,
        expected_version=1,
    )
    request = ApprovalRequest(
        request_id=UUID("00000000-0000-4000-8000-000000000012"),
        tool_call_id=UUID("00000000-0000-4000-8000-000000000013"),
        tool_name="run_tests",
        arguments_digest="0" * 64,
        reason="run project tests",
        requested_at=NOW,
    )
    waiting = transition_run(
        running,
        RunStatus.WAITING_APPROVAL,
        at=NOW,
        expected_version=2,
        pending_approval=request,
    )
    resumed = transition_run(
        waiting,
        RunStatus.RUNNING,
        at=NOW,
        expected_version=3,
    )
    assert resumed.pending_approval is None


def test_progress_resets_and_no_progress_increments_streak() -> None:
    no_progress = record_no_progress(make_run(), at=NOW, expected_version=1)
    progress = record_progress(no_progress, at=NOW, expected_version=2)
    assert no_progress.no_progress_streak == 1
    assert progress.no_progress_streak == 0


def test_failed_run_requires_stable_error_code() -> None:
    running = transition_run(
        make_run(),
        RunStatus.RUNNING,
        at=NOW,
        expected_version=1,
    )
    failed = transition_run(
        running,
        RunStatus.FAILED,
        at=NOW,
        expected_version=2,
        failure_code=ErrorCode.CHECKPOINT_INVALID,
    )
    assert failed.failure_code is ErrorCode.CHECKPOINT_INVALID
```

- [ ] **Step 2: 运行并确认失败**

```powershell
uv run pytest tests/unit/domain/test_run.py -q
```

Expected: FAIL，`repairpilot.domain.run` 不存在。

- [ ] **Step 3: 实现 Run 模型与纯转换函数**

```python
# src/repairpilot/domain/run.py
from typing import Annotated
from uuid import UUID

from pydantic import Field, computed_field, model_validator

from repairpilot.domain.base import DomainModel, UtcDateTime
from repairpilot.domain.budgets import BudgetUsage, RunBudget
from repairpilot.domain.enums import (
    AcceptanceKind,
    RunStatus,
    TestStatus,
    WorkspaceState,
)
from repairpilot.domain.errors import ErrorCode, InvalidTransition
from repairpilot.domain.workspace import PathValue, WorkspaceRef

CommandArgument = Annotated[str, Field(min_length=1, max_length=4_096)]
TERMINAL_STATUSES = frozenset({RunStatus.COMPLETED, RunStatus.FAILED, RunStatus.CANCELLED})


class RunSpec(DomainModel):
    task: str = Field(min_length=1, max_length=8_000)
    repo_ref: str = Field(min_length=1, max_length=1_024)
    base_commit: str | None = Field(default=None, max_length=128)
    test_command: tuple[CommandArgument, ...] = Field(min_length=1, max_length=64)
    allowed_paths: tuple[PathValue, ...] = Field(default=(), max_length=1_000)
    provider_profile: str = Field(min_length=1, max_length=128)


class ApprovalRequest(DomainModel):
    request_id: UUID
    tool_call_id: UUID
    tool_name: str = Field(min_length=1, max_length=128)
    arguments_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    reason: str = Field(min_length=1, max_length=8_000)
    requested_at: UtcDateTime


class RunOutcome(DomainModel):
    summary: str = Field(min_length=1, max_length=8_000)
    acceptance_kind: AcceptanceKind | None = None
    test_status: TestStatus = TestStatus.UNKNOWN
    patch_artifact_id: UUID | None = None
    error_code: ErrorCode | None = None


class AgentRun(DomainModel):
    id: UUID
    status: RunStatus
    spec: RunSpec
    budget: RunBudget
    budget_usage: BudgetUsage = BudgetUsage()
    workspace_ref: WorkspaceRef
    last_event_sequence: int = Field(default=0, ge=0)
    version: int = Field(default=1, gt=0)
    created_at: UtcDateTime
    updated_at: UtcDateTime
    completed_at: UtcDateTime | None = None
    failure_code: ErrorCode | None = None
    no_progress_streak: int = Field(default=0, ge=0)
    pending_approval: ApprovalRequest | None = None
    outcome: RunOutcome | None = None

    @computed_field
    @property
    def current_step(self) -> int:
        return self.budget_usage.steps_completed

    @computed_field
    @property
    def tool_call_count(self) -> int:
        return self.budget_usage.tool_calls_completed

    @model_validator(mode="after")
    def validate_terminal_state(self) -> AgentRun:
        if self.updated_at < self.created_at:
            raise ValueError("updated_at cannot precede created_at")
        if self.status is RunStatus.WAITING_APPROVAL:
            if self.pending_approval is None:
                raise ValueError("waiting approval requires pending_approval")
        elif self.pending_approval is not None:
            raise ValueError("pending_approval is only valid while waiting")
        if self.status is RunStatus.FAILED and self.failure_code is None:
            raise ValueError("failed run requires failure_code")
        if self.status is not RunStatus.FAILED and self.failure_code is not None:
            raise ValueError("failure_code is only valid for failed run")
        if self.status in TERMINAL_STATUSES and self.completed_at is None:
            raise ValueError("terminal run requires completed_at")
        if self.status not in TERMINAL_STATUSES and self.completed_at is not None:
            raise ValueError("completed_at is only valid for terminal run")
        return self


def new_run(
    *,
    run_id: UUID,
    spec: RunSpec,
    budget: RunBudget,
    workspace_ref: WorkspaceRef,
    created_at: UtcDateTime,
) -> AgentRun:
    return AgentRun(
        id=run_id,
        status=RunStatus.CREATED,
        spec=spec,
        budget=budget,
        workspace_ref=workspace_ref,
        created_at=created_at,
        updated_at=created_at,
    )


_TRANSITIONS: dict[RunStatus, frozenset[RunStatus]] = {
    RunStatus.CREATED: frozenset({RunStatus.RUNNING, RunStatus.CANCELLED}),
    RunStatus.RUNNING: frozenset(
        {
            RunStatus.WAITING_APPROVAL,
            RunStatus.COMPLETED,
            RunStatus.FAILED,
            RunStatus.CANCELLED,
        }
    ),
    RunStatus.WAITING_APPROVAL: frozenset({RunStatus.RUNNING, RunStatus.CANCELLED}),
    RunStatus.COMPLETED: frozenset(),
    RunStatus.FAILED: frozenset(),
    RunStatus.CANCELLED: frozenset(),
}


def transition_run(
    run: AgentRun,
    target: RunStatus,
    *,
    at: UtcDateTime,
    expected_version: int,
    failure_code: ErrorCode | None = None,
    pending_approval: ApprovalRequest | None = None,
    outcome: RunOutcome | None = None,
) -> AgentRun:
    if at < run.updated_at:
        raise InvalidTransition("updated_at cannot move backwards")
    if expected_version != run.version:
        raise InvalidTransition("run version conflict")
    if target not in _TRANSITIONS[run.status]:
        raise InvalidTransition(f"run cannot transition from {run.status} to {target}")
    if target is RunStatus.RUNNING and run.workspace_ref.state is not WorkspaceState.READY:
        raise InvalidTransition("run requires a ready workspace")
    if target is RunStatus.WAITING_APPROVAL and pending_approval is None:
        raise InvalidTransition("waiting approval requires pending_approval")
    if target is RunStatus.FAILED and failure_code is None:
        raise InvalidTransition("failed run requires failure_code")
    if target is RunStatus.COMPLETED:
        if outcome is None:
            raise InvalidTransition("completed run requires outcome")
        tested = (
            outcome.acceptance_kind is AcceptanceKind.TESTED
            and outcome.test_status is TestStatus.PASSED
        )
        non_test = outcome.acceptance_kind is AcceptanceKind.NON_TEST
        if not (tested or non_test):
            raise InvalidTransition("completed run requires verification evidence")

    terminal = target in TERMINAL_STATUSES
    return run.model_copy(
        update={
            "status": target,
            "updated_at": at,
            "version": run.version + 1,
            "completed_at": at if terminal else None,
            "failure_code": failure_code,
            "pending_approval": pending_approval,
            "outcome": outcome,
        }
    )


def record_progress(
    run: AgentRun,
    *,
    at: UtcDateTime,
    expected_version: int,
) -> AgentRun:
    if run.status in TERMINAL_STATUSES:
        raise InvalidTransition("terminal run cannot record progress")
    if at < run.updated_at:
        raise InvalidTransition("updated_at cannot move backwards")
    if expected_version != run.version:
        raise InvalidTransition("run version conflict")
    return run.model_copy(
        update={
            "no_progress_streak": 0,
            "updated_at": at,
            "version": run.version + 1,
        }
    )


def record_no_progress(
    run: AgentRun,
    *,
    at: UtcDateTime,
    expected_version: int,
) -> AgentRun:
    if run.status in TERMINAL_STATUSES:
        raise InvalidTransition("terminal run cannot record no progress")
    if at < run.updated_at:
        raise InvalidTransition("updated_at cannot move backwards")
    if expected_version != run.version:
        raise InvalidTransition("run version conflict")
    return run.model_copy(
        update={
            "no_progress_streak": run.no_progress_streak + 1,
            "updated_at": at,
            "version": run.version + 1,
        }
    )
```

- [ ] **Step 4: 运行测试与局部门禁**

```powershell
uv run pytest tests/unit/domain/test_run.py -q
uv run ruff format --check src/repairpilot/domain tests/unit/domain
uv run ruff check src/repairpilot/domain tests/unit/domain
uv run ty check --python .venv --project . src/repairpilot/domain
uv run pyright src/repairpilot/domain tests/unit/domain
```

Expected: 全部退出码为 0。

- [ ] **Step 5: 提交**

```powershell
git add src/repairpilot/domain/run.py tests/unit/domain/test_run.py
git commit -m "feat(domain): 增加 Run 聚合与显式状态机" -m "实现冻结 Run 快照、版本校验、审批状态、终止证据，以及进展和无进展计数转换。"
```

---

### Task 6: Event 容器与核心事件

**Files:**

- Create: `src/repairpilot/domain/events.py`
- Test: `tests/unit/domain/test_events_core.py`

**Interfaces:**

- Consumes: `AgentProtocolVersion`、`RunSpec`、`RunBudget`、`AgentAction`
- Produces: `AgentEvent` 判别联合
- Produces: `EventAdapter`
- Produces: `RUN_CREATED` 到 `ACTION_REJECTED` 的强类型事件

- [ ] **Step 1: 写核心 Event 失败测试**

```python
# tests/unit/domain/test_events_core.py
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

import pytest
from pydantic import ValidationError

from repairpilot.domain.actions import FinishAction
from repairpilot.domain.budgets import RunBudget
from repairpilot.domain.events import (
    ActionParsedEvent,
    ActionParsedPayload,
    EmptyPayload,
    EventAdapter,
    RunCreatedEvent,
    RunCreatedPayload,
    RunStartedEvent,
)
from repairpilot.domain.run import RunSpec

NOW = datetime(2026, 11, 27, 12, tzinfo=UTC)
RUN_ID = UUID("00000000-0000-4000-8000-000000000020")


def test_run_created_event_round_trips() -> None:
    event = RunCreatedEvent(
        event_id=UUID("00000000-0000-4000-8000-000000000021"),
        run_id=RUN_ID,
        sequence=1,
        created_at=NOW,
        payload=RunCreatedPayload(
            spec=RunSpec(
                task="fix null check",
                repo_ref="fixture",
                test_command=("pytest", "-q"),
                provider_profile="mock",
            ),
            budget=RunBudget(
                max_steps=5,
                max_tool_calls=10,
                max_input_tokens=1000,
                max_output_tokens=500,
                max_cost_usd=Decimal("0.10"),
                max_wall_time_seconds=300,
                no_progress_limit=2,
            ),
        ),
    )
    parsed = EventAdapter.validate_json(event.model_dump_json())
    assert isinstance(parsed, RunCreatedEvent)
    assert parsed.sequence == 1


def test_action_parsed_event_embeds_action_union() -> None:
    event = ActionParsedEvent(
        event_id=UUID("00000000-0000-4000-8000-000000000022"),
        run_id=RUN_ID,
        sequence=2,
        created_at=NOW,
        payload=ActionParsedPayload(
            step=1,
            action=FinishAction(summary="all tests pass"),
        ),
    )
    assert event.payload.action.type == "FINISH"


def test_sequence_must_be_positive() -> None:
    with pytest.raises(ValidationError):
        RunStartedEvent(
            event_id=UUID("00000000-0000-4000-8000-000000000023"),
            run_id=RUN_ID,
            sequence=0,
            created_at=NOW,
            payload=EmptyPayload(),
        )
```

- [ ] **Step 2: 运行并确认失败**

```powershell
uv run pytest tests/unit/domain/test_events_core.py -q
```

Expected: FAIL，`repairpilot.domain.events` 不存在。

- [ ] **Step 3: 实现事件基类、核心 payload 与联合**

```python
# src/repairpilot/domain/events.py
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, TypeAdapter

from repairpilot.domain.actions import AgentAction
from repairpilot.domain.base import (
    AgentProtocolVersion,
    DomainModel,
    UtcDateTime,
)
from repairpilot.domain.budgets import RunBudget
from repairpilot.domain.errors import ErrorCode
from repairpilot.domain.run import RunSpec


class EventBase(DomainModel):
    event_id: UUID
    run_id: UUID
    sequence: int = Field(ge=1)
    schema_version: AgentProtocolVersion = "agent-protocol-v1"
    created_at: UtcDateTime
    causation_id: UUID | None = None
    correlation_id: UUID | None = None


class EmptyPayload(DomainModel):
    pass


class RunCreatedPayload(DomainModel):
    spec: RunSpec
    budget: RunBudget


class ModelRequestedPayload(DomainModel):
    step: int = Field(ge=0)
    provider: str = Field(min_length=1, max_length=128)
    model: str = Field(min_length=1, max_length=128)
    request_artifact_id: UUID | None = None


class ModelRespondedPayload(DomainModel):
    step: int = Field(ge=0)
    response_artifact_id: UUID | None = None
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    cost_usd: Decimal | None = Field(default=None, ge=0)


class ActionParsedPayload(DomainModel):
    step: int = Field(ge=0)
    action: AgentAction


class ActionRejectedPayload(DomainModel):
    step: int = Field(ge=0)
    error_code: ErrorCode
    message: str = Field(min_length=1, max_length=8_000)


class RunCreatedEvent(EventBase):
    type: Literal["RUN_CREATED"] = "RUN_CREATED"
    payload: RunCreatedPayload


class RunStartedEvent(EventBase):
    type: Literal["RUN_STARTED"] = "RUN_STARTED"
    payload: EmptyPayload = EmptyPayload()


class ModelRequestedEvent(EventBase):
    type: Literal["MODEL_REQUESTED"] = "MODEL_REQUESTED"
    payload: ModelRequestedPayload


class ModelRespondedEvent(EventBase):
    type: Literal["MODEL_RESPONDED"] = "MODEL_RESPONDED"
    payload: ModelRespondedPayload


class ActionParsedEvent(EventBase):
    type: Literal["ACTION_PARSED"] = "ACTION_PARSED"
    payload: ActionParsedPayload


class ActionRejectedEvent(EventBase):
    type: Literal["ACTION_REJECTED"] = "ACTION_REJECTED"
    payload: ActionRejectedPayload


AgentEvent = Annotated[
    RunCreatedEvent
    | RunStartedEvent
    | ModelRequestedEvent
    | ModelRespondedEvent
    | ActionParsedEvent
    | ActionRejectedEvent,
    Field(discriminator="type"),
]
EventAdapter = TypeAdapter(AgentEvent)
```

- [ ] **Step 4: 运行测试与局部门禁**

```powershell
uv run pytest tests/unit/domain/test_events_core.py -q
uv run ruff format --check src/repairpilot/domain tests/unit/domain
uv run ruff check src/repairpilot/domain tests/unit/domain
uv run ty check --python .venv --project . src/repairpilot/domain
uv run pyright src/repairpilot/domain tests/unit/domain
```

Expected: 全部退出码为 0。

- [ ] **Step 5: 提交**

```powershell
git add src/repairpilot/domain/events.py tests/unit/domain/test_events_core.py
git commit -m "feat(domain): 增加事件容器与核心执行事件" -m "建立统一 Event 信封，并强类型定义 Run 生命周期、模型调用和 Action 解析事件。"
```

---

### Task 7: 工具、审批、上下文与终止事件

**Files:**

- Modify: `src/repairpilot/domain/events.py`
- Test: `tests/unit/domain/test_events_remaining.py`

**Interfaces:**

- Consumes: Task 6 的 `EventBase`、`EventAdapter`
- Produces: 全部剩余 payload 和 Event 类
- Produces: 覆盖 `EventType` 全集的 `AgentEvent`

- [ ] **Step 1: 写剩余事件失败测试**

```python
# tests/unit/domain/test_events_remaining.py
from datetime import UTC, datetime
from uuid import UUID

from pydantic import TypeAdapter

from repairpilot.domain.enums import EventType
from repairpilot.domain.events import AgentEvent


def test_event_union_covers_every_declared_event_type() -> None:
    adapter = TypeAdapter(AgentEvent)
    schema = adapter.json_schema()
    mapping = schema["discriminator"]["mapping"]
    assert set(mapping) == {event.value for event in EventType}


def test_tool_finished_event_accepts_observation() -> None:
    from repairpilot.domain.enums import ToolCallStatus
    from repairpilot.domain.events import ToolFinishedEvent, ToolFinishedPayload
    from repairpilot.domain.tooling import Observation

    event = ToolFinishedEvent(
        event_id=UUID("00000000-0000-4000-8000-000000000030"),
        run_id=UUID("00000000-0000-4000-8000-000000000031"),
        sequence=3,
        created_at=datetime(2026, 11, 27, tzinfo=UTC),
        payload=ToolFinishedPayload(
            tool_call_id=UUID("00000000-0000-4000-8000-000000000032"),
            tool_name="run_tests",
            duration_ms=20,
            observation=Observation(
                status=ToolCallStatus.SUCCEEDED,
                summary="1 test passed",
            ),
        ),
    )
    assert event.type == "TOOL_FINISHED"
```

- [ ] **Step 2: 运行并确认失败**

```powershell
uv run pytest tests/unit/domain/test_events_remaining.py -q
```

Expected: FAIL，剩余事件类型不存在。

- [ ] **Step 3: 扩展 Event payload 与类**

在 `events.py` 的现有 imports 和 payload 区域增加：

```python
from repairpilot.domain.enums import (
    AcceptanceKind,
    PolicyDecision,
    TestStatus,
)
from repairpilot.domain.tooling import ArgumentsDigest, Observation


class PolicyDecidedPayload(DomainModel):
    tool_call_id: UUID
    tool_name: str = Field(min_length=1, max_length=128)
    decision: PolicyDecision
    reason_code: str = Field(min_length=1, max_length=128)


class ApprovalRequestedPayload(DomainModel):
    tool_call_id: UUID
    tool_name: str = Field(min_length=1, max_length=128)
    arguments_digest: ArgumentsDigest
    reason: str = Field(min_length=1, max_length=8_000)


class ApprovalGrantedPayload(DomainModel):
    tool_call_id: UUID
    decision_reason: str = Field(min_length=1, max_length=8_000)


class ApprovalDeniedPayload(DomainModel):
    tool_call_id: UUID
    decision_reason: str = Field(min_length=1, max_length=8_000)


class ToolStartedPayload(DomainModel):
    tool_call_id: UUID
    tool_name: str = Field(min_length=1, max_length=128)
    arguments_digest: ArgumentsDigest


class ToolFinishedPayload(DomainModel):
    tool_call_id: UUID
    tool_name: str = Field(min_length=1, max_length=128)
    observation: Observation
    duration_ms: int = Field(ge=0)


class ToolFailedPayload(DomainModel):
    tool_call_id: UUID
    tool_name: str = Field(min_length=1, max_length=128)
    error_code: ErrorCode
    duration_ms: int = Field(ge=0)


class ObservationRecordedPayload(DomainModel):
    tool_call_id: UUID
    observation: Observation


class ContextCompactionStartedPayload(DomainModel):
    step: int = Field(ge=0)
    reason: str = Field(min_length=1, max_length=8_000)
    estimated_input_tokens: int = Field(ge=0)


class ContextCompactedPayload(DomainModel):
    step: int = Field(ge=0)
    summary_artifact_id: UUID
    input_tokens_after: int = Field(ge=0)


class CheckpointSavedPayload(DomainModel):
    checkpoint_id: UUID
    checkpoint_version: Literal["checkpoint-v1"] = "checkpoint-v1"
    last_event_sequence: int = Field(ge=1)


class RunResumedPayload(DomainModel):
    checkpoint_id: UUID
    previous_sequence: int = Field(ge=0)


class RunCompletedPayload(DomainModel):
    summary: str = Field(min_length=1, max_length=8_000)
    acceptance_kind: AcceptanceKind
    test_status: TestStatus
    patch_artifact_id: UUID | None = None


class RunFailedPayload(DomainModel):
    error_code: ErrorCode
    summary: str = Field(min_length=1, max_length=8_000)


class RunCancelledPayload(DomainModel):
    reason: str = Field(min_length=1, max_length=8_000)
    cancelled_by: str = Field(min_length=1, max_length=128)
```

在同一文件的事件类区域增加：

```python
class PolicyDecidedEvent(EventBase):
    type: Literal["POLICY_DECIDED"] = "POLICY_DECIDED"
    payload: PolicyDecidedPayload


class ApprovalRequestedEvent(EventBase):
    type: Literal["APPROVAL_REQUESTED"] = "APPROVAL_REQUESTED"
    payload: ApprovalRequestedPayload


class ApprovalGrantedEvent(EventBase):
    type: Literal["APPROVAL_GRANTED"] = "APPROVAL_GRANTED"
    payload: ApprovalGrantedPayload


class ApprovalDeniedEvent(EventBase):
    type: Literal["APPROVAL_DENIED"] = "APPROVAL_DENIED"
    payload: ApprovalDeniedPayload


class ToolStartedEvent(EventBase):
    type: Literal["TOOL_STARTED"] = "TOOL_STARTED"
    payload: ToolStartedPayload


class ToolFinishedEvent(EventBase):
    type: Literal["TOOL_FINISHED"] = "TOOL_FINISHED"
    payload: ToolFinishedPayload


class ToolFailedEvent(EventBase):
    type: Literal["TOOL_FAILED"] = "TOOL_FAILED"
    payload: ToolFailedPayload


class ObservationRecordedEvent(EventBase):
    type: Literal["OBSERVATION_RECORDED"] = "OBSERVATION_RECORDED"
    payload: ObservationRecordedPayload


class ContextCompactionStartedEvent(EventBase):
    type: Literal["CONTEXT_COMPACTION_STARTED"] = "CONTEXT_COMPACTION_STARTED"
    payload: ContextCompactionStartedPayload


class ContextCompactedEvent(EventBase):
    type: Literal["CONTEXT_COMPACTED"] = "CONTEXT_COMPACTED"
    payload: ContextCompactedPayload


class CheckpointSavedEvent(EventBase):
    type: Literal["CHECKPOINT_SAVED"] = "CHECKPOINT_SAVED"
    payload: CheckpointSavedPayload


class RunResumedEvent(EventBase):
    type: Literal["RUN_RESUMED"] = "RUN_RESUMED"
    payload: RunResumedPayload


class RunCompletedEvent(EventBase):
    type: Literal["RUN_COMPLETED"] = "RUN_COMPLETED"
    payload: RunCompletedPayload


class RunFailedEvent(EventBase):
    type: Literal["RUN_FAILED"] = "RUN_FAILED"
    payload: RunFailedPayload


class RunCancelledEvent(EventBase):
    type: Literal["RUN_CANCELLED"] = "RUN_CANCELLED"
    payload: RunCancelledPayload
```

将 `AgentEvent` 和 `EventAdapter` 替换为完整联合：

```python
AgentEvent = Annotated[
    RunCreatedEvent
    | RunStartedEvent
    | ModelRequestedEvent
    | ModelRespondedEvent
    | ActionParsedEvent
    | ActionRejectedEvent
    | PolicyDecidedEvent
    | ApprovalRequestedEvent
    | ApprovalGrantedEvent
    | ApprovalDeniedEvent
    | ToolStartedEvent
    | ToolFinishedEvent
    | ToolFailedEvent
    | ObservationRecordedEvent
    | ContextCompactionStartedEvent
    | ContextCompactedEvent
    | CheckpointSavedEvent
    | RunResumedEvent
    | RunCompletedEvent
    | RunFailedEvent
    | RunCancelledEvent,
    Field(discriminator="type"),
]
EventAdapter = TypeAdapter(AgentEvent)
```

- [ ] **Step 4: 运行测试与局部门禁**

```powershell
uv run pytest tests/unit/domain/test_events_core.py tests/unit/domain/test_events_remaining.py -q
uv run ruff format --check src/repairpilot/domain tests/unit/domain
uv run ruff check src/repairpilot/domain tests/unit/domain
uv run ty check --python .venv --project . src/repairpilot/domain
uv run pyright src/repairpilot/domain tests/unit/domain
```

Expected: 全部退出码为 0，判别联合映射包含 21 种 Event type。

- [ ] **Step 5: 提交**

```powershell
git add src/repairpilot/domain/events.py tests/unit/domain/test_events_remaining.py
git commit -m "feat(domain): 补全工具审批与终止事件契约" -m "覆盖 Policy、审批、工具、Observation、Context、Checkpoint、Resume 和终止事件，形成完整 Event 判别联合。"
```

---

### Task 8: Checkpoint 与恢复前校验

**Files:**

- Create: `src/repairpilot/domain/checkpoint.py`
- Test: `tests/unit/domain/test_checkpoint.py`

**Interfaces:**

- Consumes: `CheckpointSchemaVersion`、`WorkspaceRef`、`TestStatus`、`AgentRun`
- Produces: `Checkpoint`
- Produces: `validate_checkpoint_for_resume()`

- [ ] **Step 1: 写 Checkpoint 失败测试**

```python
# tests/unit/domain/test_checkpoint.py
from datetime import UTC, datetime
from uuid import UUID

import pytest

from repairpilot.domain.checkpoint import Checkpoint, validate_checkpoint_for_resume
from repairpilot.domain.enums import TestStatus as CheckpointTestStatus
from repairpilot.domain.enums import WorkspaceKind, WorkspaceState
from repairpilot.domain.errors import CheckpointInvalid
from repairpilot.domain.workspace import WorkspaceRef

NOW = datetime(2026, 11, 27, 12, tzinfo=UTC)


def make_workspace() -> WorkspaceRef:
    return WorkspaceRef(
        workspace_id=UUID("00000000-0000-4000-8000-000000000040"),
        kind=WorkspaceKind.DOCKER,
        state=WorkspaceState.READY,
        base_commit="abc123",
        created_at=NOW,
    )


def make_checkpoint() -> Checkpoint:
    return Checkpoint(
        checkpoint_id=UUID("00000000-0000-4000-8000-000000000041"),
        run_id=UUID("00000000-0000-4000-8000-000000000042"),
        version=1,
        last_event_sequence=3,
        next_step=2,
        completed_tool_call_ids=(),
        workspace_ref=make_workspace(),
        last_test_status=CheckpointTestStatus.PASSED,
        created_at=NOW,
    )


def test_checkpoint_cannot_exceed_persisted_event_sequence() -> None:
    class RunView:
        id = UUID("00000000-0000-4000-8000-000000000042")
        workspace_ref = make_workspace()
        last_event_sequence = 3

    with pytest.raises(CheckpointInvalid):
        validate_checkpoint_for_resume(
            make_checkpoint(),
            RunView(),
            persisted_event_sequence=2,
        )


def test_valid_checkpoint_matches_run_and_workspace() -> None:
    class RunView:
        id = UUID("00000000-0000-4000-8000-000000000042")
        workspace_ref = make_workspace()
        last_event_sequence = 3

    validate_checkpoint_for_resume(
        make_checkpoint(),
        RunView(),
        persisted_event_sequence=3,
    )
```

- [ ] **Step 2: 运行并确认失败**

```powershell
uv run pytest tests/unit/domain/test_checkpoint.py -q
```

Expected: FAIL，`repairpilot.domain.checkpoint` 不存在。

- [ ] **Step 3: 实现 Checkpoint**

```python
# src/repairpilot/domain/checkpoint.py
from typing import Protocol
from uuid import UUID

from pydantic import Field

from repairpilot.domain.base import CheckpointSchemaVersion, DomainModel, UtcDateTime
from repairpilot.domain.enums import TestStatus
from repairpilot.domain.errors import CheckpointInvalid
from repairpilot.domain.workspace import WorkspaceRef


class Checkpoint(DomainModel):
    checkpoint_id: UUID
    run_id: UUID
    checkpoint_version: CheckpointSchemaVersion = "checkpoint-v1"
    version: int = Field(gt=0)
    last_event_sequence: int = Field(gt=0)
    next_step: int = Field(ge=0)
    completed_tool_call_ids: tuple[UUID, ...] = Field(default=(), max_length=10_000)
    workspace_ref: WorkspaceRef
    context_summary_artifact_id: UUID | None = None
    last_test_status: TestStatus = TestStatus.UNKNOWN
    created_at: UtcDateTime


class RunCheckpointView(Protocol):
    id: UUID
    workspace_ref: WorkspaceRef
    last_event_sequence: int


def validate_checkpoint_for_resume(
    checkpoint: Checkpoint,
    run: RunCheckpointView,
    *,
    persisted_event_sequence: int,
) -> None:
    if checkpoint.run_id != run.id:
        raise CheckpointInvalid("checkpoint belongs to a different run")
    if checkpoint.last_event_sequence > persisted_event_sequence:
        raise CheckpointInvalid("checkpoint references an uncommitted event")
    if checkpoint.last_event_sequence > run.last_event_sequence:
        raise CheckpointInvalid("checkpoint is ahead of run projection")
    if checkpoint.workspace_ref != run.workspace_ref:
        raise CheckpointInvalid("checkpoint workspace does not match run")
```

- [ ] **Step 4: 运行测试与局部门禁**

```powershell
uv run pytest tests/unit/domain/test_checkpoint.py -q
uv run ruff format --check src/repairpilot/domain tests/unit/domain
uv run ruff check src/repairpilot/domain tests/unit/domain
uv run ty check --python .venv --project . src/repairpilot/domain
uv run pyright src/repairpilot/domain tests/unit/domain
```

Expected: 全部退出码为 0。

- [ ] **Step 5: 提交**

```powershell
git add src/repairpilot/domain/checkpoint.py tests/unit/domain/test_checkpoint.py
git commit -m "feat(domain): 增加检查点与恢复前一致性校验" -m "定义 checkpoint-v1 快照，并阻止跨 Run、未落盘事件和 Workspace 不匹配的恢复。"
```

---

### Task 9: 四个最小 Port 与架构门禁

**Files:**

- Create: `src/repairpilot/ports/model_provider.py`
- Create: `src/repairpilot/ports/workspace.py`
- Create: `src/repairpilot/ports/sandbox.py`
- Create: `src/repairpilot/ports/event_store.py`
- Modify: `src/repairpilot/ports/__init__.py`
- Modify: `pyproject.toml`
- Test: `tests/contract/ports/test_protocol_conformance.py`

**Interfaces:**

- Consumes: `ModelRequest`、`ModelResponse`、`WorkspaceSpec`、`WorkspaceRef`、
  `CommandResult`、`AgentEvent`、`Checkpoint`
- Produces: `ModelProvider`、`WorkspaceProvider`、`SandboxProvider`、`EventStore`

- [ ] **Step 1: 写 Port 结构契约测试**

```python
# tests/contract/ports/test_protocol_conformance.py
from uuid import UUID

from repairpilot.domain.checkpoint import Checkpoint
from repairpilot.domain.events import AgentEvent
from repairpilot.domain.model import ModelRequest, ModelResponse
from repairpilot.domain.tooling import CommandResult
from repairpilot.domain.workspace import WorkspaceRef, WorkspaceSpec
from repairpilot.ports.event_store import EventStore
from repairpilot.ports.model_provider import ModelProvider
from repairpilot.ports.sandbox import SandboxProvider
from repairpilot.ports.workspace import WorkspaceProvider


class FakeModelProvider:
    async def generate(self, request: ModelRequest) -> ModelResponse:
        return ModelResponse(
            content=request.messages[0].content,
            input_tokens=1,
            output_tokens=1,
        )


class FakeWorkspaceProvider:
    async def create(self, spec: WorkspaceSpec) -> WorkspaceRef:
        raise NotImplementedError

    async def destroy(self, workspace: WorkspaceRef) -> None:
        return None


class FakeSandboxProvider:
    async def execute(
        self,
        workspace: WorkspaceRef,
        command: tuple[str, ...],
        *,
        timeout_seconds: int,
        max_output_bytes: int,
    ) -> CommandResult:
        raise NotImplementedError


class FakeEventStore:
    async def append(
        self,
        event: AgentEvent,
        *,
        expected_last_sequence: int,
    ) -> None:
        return None

    async def list_events(
        self,
        run_id: UUID,
        *,
        after_sequence: int = 0,
        limit: int = 100,
    ) -> tuple[AgentEvent, ...]:
        return ()

    async def latest_checkpoint(self, run_id: UUID) -> Checkpoint | None:
        return None

    async def save_checkpoint(self, checkpoint: Checkpoint) -> None:
        return None


def test_fake_adapters_match_minimal_port_shapes() -> None:
    assert isinstance(FakeModelProvider(), ModelProvider)
    assert isinstance(FakeWorkspaceProvider(), WorkspaceProvider)
    assert isinstance(FakeSandboxProvider(), SandboxProvider)
    assert isinstance(FakeEventStore(), EventStore)
```

- [ ] **Step 2: 运行并确认失败**

```powershell
uv run pytest tests/contract/ports/test_protocol_conformance.py -q
```

Expected: FAIL，Port 模块不存在。

- [ ] **Step 3: 实现四个 Protocol**

```python
# src/repairpilot/ports/model_provider.py
from typing import Protocol, runtime_checkable

from repairpilot.domain.model import ModelRequest, ModelResponse


@runtime_checkable
class ModelProvider(Protocol):
    async def generate(self, request: ModelRequest) -> ModelResponse: ...
```

```python
# src/repairpilot/ports/workspace.py
from typing import Protocol, runtime_checkable

from repairpilot.domain.workspace import WorkspaceRef, WorkspaceSpec


@runtime_checkable
class WorkspaceProvider(Protocol):
    async def create(self, spec: WorkspaceSpec) -> WorkspaceRef: ...

    async def destroy(self, workspace: WorkspaceRef) -> None: ...
```

```python
# src/repairpilot/ports/sandbox.py
from typing import Protocol, runtime_checkable

from repairpilot.domain.tooling import CommandResult
from repairpilot.domain.workspace import WorkspaceRef


@runtime_checkable
class SandboxProvider(Protocol):
    async def execute(
        self,
        workspace: WorkspaceRef,
        command: tuple[str, ...],
        *,
        timeout_seconds: int,
        max_output_bytes: int,
    ) -> CommandResult: ...
```

```python
# src/repairpilot/ports/event_store.py
from typing import Protocol, runtime_checkable
from uuid import UUID

from repairpilot.domain.checkpoint import Checkpoint
from repairpilot.domain.events import AgentEvent


@runtime_checkable
class EventStore(Protocol):
    async def append(
        self,
        event: AgentEvent,
        *,
        expected_last_sequence: int,
    ) -> None: ...

    async def list_events(
        self,
        run_id: UUID,
        *,
        after_sequence: int = 0,
        limit: int = 100,
    ) -> tuple[AgentEvent, ...]: ...

    async def latest_checkpoint(self, run_id: UUID) -> Checkpoint | None: ...

    async def save_checkpoint(self, checkpoint: Checkpoint) -> None: ...
```

```python
# src/repairpilot/ports/__init__.py
"""Boundary protocols for external systems."""

from repairpilot.ports.event_store import EventStore
from repairpilot.ports.model_provider import ModelProvider
from repairpilot.ports.sandbox import SandboxProvider
from repairpilot.ports.workspace import WorkspaceProvider

__all__ = [
    "EventStore",
    "ModelProvider",
    "SandboxProvider",
    "WorkspaceProvider",
]
```

- [ ] **Step 4: 增加架构依赖契约**

在 `pyproject.toml` 的 import-linter 契约末尾增加：

```toml
[[tool.importlinter.contracts]]
name = "Domain cannot depend on ports or outer layers"
type = "forbidden"
source_modules = ["repairpilot.domain"]
forbidden_modules = [
  "repairpilot.ports",
  "repairpilot.runtime",
  "repairpilot.application",
  "repairpilot.api",
  "repairpilot.adapters",
]

[[tool.importlinter.contracts]]
name = "Ports cannot depend on outer layers"
type = "forbidden"
source_modules = ["repairpilot.ports"]
forbidden_modules = [
  "repairpilot.runtime",
  "repairpilot.application",
  "repairpilot.api",
  "repairpilot.adapters",
]

[[tool.importlinter.contracts]]
name = "Runtime cannot depend on infrastructure or outer layers"
type = "forbidden"
source_modules = ["repairpilot.runtime"]
forbidden_modules = [
  "fastapi",
  "sqlalchemy",
  "sqlmodel",
  "httpx",
  "docker",
  "repairpilot.application",
  "repairpilot.api",
  "repairpilot.adapters",
]
```

- [ ] **Step 5: 运行 Ports 与架构门禁**

```powershell
uv run pytest tests/contract/ports/test_protocol_conformance.py -q
uv run ruff format --check src/repairpilot/ports tests/contract/ports
uv run ruff check src/repairpilot/ports tests/contract/ports
uv run ty check --python .venv --project . src
uv run pyright
uv run lint-imports
```

Expected: Port 契约测试通过；全部 import-linter 契约 KEPT。

- [ ] **Step 6: 提交**

```powershell
git add src/repairpilot/ports tests/contract/ports pyproject.toml
git commit -m "feat(ports): 增加四个最小 Port 与依赖边界" -m "定义模型、Workspace、Sandbox 和 EventStore Protocol，并通过 import-linter 阻止 Domain、Ports、Runtime 反向依赖。"
```

---

### Task 10: Schema 快照、文档收口与阶段标签

**Files:**

- Create: `tests/contract/schema_adapters.py`
- Create: `tests/contract/update_schema_snapshots.py`
- Create: `tests/contract/test_schema_snapshots.py`
- Create: `tests/contract/schemas/action.schema.json`
- Create: `tests/contract/schemas/event.schema.json`
- Create: `tests/contract/schemas/checkpoint.schema.json`
- Modify: `README.md`
- Modify: `docs/engineering/progress.md`
- Create: `docs/stages/v1-02-domain-protocols.md`

**Interfaces:**

- Consumes: `AgentAction`、`AgentEvent`、`Checkpoint`
- Produces: 三个版本化 JSON Schema 基线
- Produces: V1-02 阶段报告和完成标签

- [ ] **Step 1: 写 Schema 快照失败测试**

```python
# tests/contract/schema_adapters.py
from pydantic import TypeAdapter

from repairpilot.domain.actions import AgentAction
from repairpilot.domain.checkpoint import Checkpoint
from repairpilot.domain.events import AgentEvent

SNAPSHOT_ADAPTERS = {
    "action.schema.json": TypeAdapter(AgentAction),
    "event.schema.json": TypeAdapter(AgentEvent),
    "checkpoint.schema.json": TypeAdapter(Checkpoint),
}
```

```python
# tests/contract/test_schema_snapshots.py
import json
from pathlib import Path

from tests.contract.schema_adapters import SNAPSHOT_ADAPTERS

SCHEMA_DIR = Path(__file__).parent / "schemas"


def test_protocol_schema_snapshots_are_current() -> None:
    for filename, adapter in SNAPSHOT_ADAPTERS.items():
        expected = json.loads((SCHEMA_DIR / filename).read_text(encoding="utf-8"))
        assert adapter.json_schema() == expected
```

- [ ] **Step 2: 运行并确认失败**

```powershell
uv run pytest tests/contract/test_schema_snapshots.py -q
```

Expected: FAIL，schema 目录或快照文件不存在。

- [ ] **Step 3: 增加显式快照生成工具**

```python
# tests/contract/update_schema_snapshots.py
import json
from pathlib import Path

from tests.contract.schema_adapters import SNAPSHOT_ADAPTERS

SCHEMA_DIR = Path(__file__).parent / "schemas"


def main() -> None:
    SCHEMA_DIR.mkdir(parents=True, exist_ok=True)
    for filename, adapter in SNAPSHOT_ADAPTERS.items():
        content = json.dumps(
            adapter.json_schema(),
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
        (SCHEMA_DIR / filename).write_text(
            f"{content}\n",
            encoding="utf-8",
            newline="\n",
        )


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: 生成并验证快照**

```powershell
uv run python -m tests.contract.update_schema_snapshots
uv run pytest tests/contract/test_schema_snapshots.py -q
```

Expected: 三个 `*.schema.json` 文件生成，测试通过。

- [ ] **Step 5: 核对快照内容**

人工确认：

- Action 快照包含 `TOOL_CALL`、`REQUEST_APPROVAL`、`FINISH`。
- Event 快照的 discriminator mapping 包含全部 21 种事件。
- Checkpoint 快照包含 `checkpoint-v1`。
- 快照不包含 `storage_ref` 的公开 API 示例或任何密钥。

- [ ] **Step 6: 更新 README 与进度**

`README.md` 的当前状态改为 V1-02 完成，列出冻结 Domain、状态机、强类型
Action/Event/Checkpoint、四个 Port 和 Schema 契约；继续明确没有 Agent Loop、工具执行、
数据库或 Docker 实现。

`docs/engineering/progress.md`：

- 最后更新改为 2026-11-27。
- V1-02 状态改为“已完成”。
- 测试基线写实际通过数量。
- 下一步改为等待用户阅读 V1-02 源码并确认 V1-03。
- 记录 Schema 快照和已知局限。

创建 `docs/stages/v1-02-domain-protocols.md`，必须包含：

- 标签 `v1.02-domain-protocols` 指向最终提交。
- 修改文件。
- 实际执行的命令和真实结果。
- 已知局限。
- 与计划偏差。
- 源码阅读顺序。
- 5 个源码理解问题。
- 一个可手动破坏并观察失败的实验。

- [ ] **Step 7: 运行完整质量门禁**

```powershell
uv sync --all-groups
uv run ruff format --check .
uv run ruff check .
uv run ty check --python .venv --project . src
uv run pyright
uv run lint-imports
uv run pytest tests/unit tests/contract -q
git diff --check
```

Expected: 全部退出码为 0；阶段报告记录真实测试数量。

- [ ] **Step 8: 提交并打标签**

```powershell
git add tests/contract README.md docs
git commit -m "docs(v1-02): 完成领域契约阶段收口" -m "锁定 Action、Event、Checkpoint Schema 快照，更新运行说明与进度，并记录阶段验证、局限和源码阅读指南。"
git tag v1.02-domain-protocols
```

验证：

```powershell
git status --short
git rev-parse v1.02-domain-protocols
git log --oneline -10
```

Expected: 工作区干净，标签指向阶段最终提交。

---

## 阶段验收清单

- [ ] `DomainModel` 冻结、拒绝未知字段、统一 UTC 并限制 JSON 对象大小。
- [ ] RunBudget、BudgetUsage、BudgetDelta 与硬预算错误有确定性测试。
- [ ] Run 与 Workspace 的全部合法和非法转换有测试。
- [ ] Action 判别联合拒绝未知类型与错误字段。
- [ ] Event discriminator 完整覆盖 21 种事件类型。
- [ ] Checkpoint 阻止跨 Run、未落盘事件和 Workspace 不匹配恢复。
- [ ] 四个 Port 只包含批准的最小方法。
- [ ] Domain、Ports、Runtime 的 import-linter 契约全部 KEPT。
- [ ] Action、Event、Checkpoint JSON Schema 快照存在且通过比较。
- [ ] Ruff、ty、Pyright、pytest 和 `git diff --check` 全部通过。
- [ ] README、阶段报告和 progress.md 已更新。
- [ ] 工作区干净并创建 `v1.02-domain-protocols` 标签。
- [ ] 停止工作，不进入 V1-03。

## 计划自审结果

- Spec 覆盖：范围、字段边界、预算、Run、Action、Event、Checkpoint、四个 Port、
  Schema 快照、架构门禁和阶段收口均有对应任务。
- 类型一致性：`AgentAction`、`AgentEvent`、`RunBudget`、`BudgetUsage`、
  `WorkspaceRef`、`Observation`、`Checkpoint` 和 Port 方法签名在跨任务引用中保持一致。
- 范围检查：没有数据库、Docker、Agent Loop、Tool Registry、Context Builder、
  API Run 或远程执行任务。
