# Unified New Chat, Automatic Titles, and Repository Picker Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the two session modes with one atomic new-chat flow, add default isolated workspaces, model-generated titles, persistent rename, draft restoration, and a local native repository picker.

**Architecture:** Extend the existing `PROJECT` mode into a Workspace Session whose repository is optional, while retaining old `CHAT` rows for compatibility. Introduce an atomic start endpoint, title-generation events with optimistic concurrency, a loopback-only native folder picker adapter, and a single persisted frontend draft.

**Tech Stack:** Python 3.14, FastAPI, Pydantic, SQLAlchemy async, Alembic, Git, Powershell/WinForms folder picker, React 19, TypeScript, TanStack Router/Query, Tailwind CSS 4, Radix UI, Vitest, Playwright.

**Spec:** `docs/superpowers/specs/2026-11-30-unified-new-chat-title-and-repository-picker-design.md`

## Global Constraints

- All visible frontend copy is Chinese; code identifiers and tests may be English.
- New sessions use `mode=PROJECT`; do not create new `CHAT` sessions from the web UI.
- Old `CHAT` sessions remain readable, renameable, archivable, restorable, and usable for conversation.
- No repository creates a dedicated empty Git workspace beneath `CODETURN_WORKSPACE_ROOT`.
- A selected repository must resolve inside `CODETURN_ALLOWED_WORKSPACE_ROOT` and be the Git repository root.
- Default Workspace creation creates no README or other business file.
- The default test command remains `python -m pytest -q`.
- The atomic start operation persists Session, first Message, first Turn, and initial Events in one database transaction.
- Automatic title generation happens after commit and never blocks the first Turn.
- Model title failure leaves the deterministic first-sentence title unchanged.
- A model title must not overwrite a newer manual rename.
- `SESSION_TITLE_UPDATED` is the only title-change event type.
- The repository picker is loopback-only and returns only a root-relative POSIX path.
- Only one repository picker dialog may open at a time.
- The new-chat draft key is exactly `codeturn.new-chat-draft.v1`.
- Only one new-chat draft is retained; it contains prompt and repository path.
- Draft clears only after the atomic start request succeeds.
- The sidebar and page label are exactly `新聊天`.
- Do not modify Sandbox isolation, approval semantics, Event ordering, or tool policy.
- Do not read, modify, stage, or commit `.superpowers/`.

## File Structure

| Area | Files | Responsibility |
|---|---|---|
| Workspace domain | `src/codeturn/domain/session.py`, `domain/workspace.py`, `adapters/workspace/local_workspace.py`, `adapters/workspace/snapshot.py` | Optional repository binding and empty workspace initialization |
| Atomic start | `ports/session_store.py`, `adapters/database/session_store.py`, `application/event_projection.py`, `application/session_service.py` | One transaction for Session, first Turn, first Message, and Events |
| Titles | `domain/enums.py`, `application/session_titles.py`, `application/session_service.py`, `api/schemas.py`, `api/routes/sessions.py` | Automatic title generation, rename, event, and version conflict |
| Repository picker | `adapters/workspace/folder_picker.py`, `api/routes/workspaces.py`, `api/app.py`, `composition.py` | Windows folder dialog, root validation, loopback-only endpoint |
| New-chat frontend | `web/src/features/sessions/SessionsPage.tsx`, `new-chat-draft.ts`, `session-title.ts`, `SessionRail.tsx`, `SessionIndex.tsx`, `SessionHeader.tsx` | Central composer, draft restoration, optional picker, Chinese labels |
| Rename frontend | `RenameSessionDialog.tsx`, `SessionPage.tsx`, `useSessionEventStream.ts` | Header rename and auto-title refresh |
| API client/types | `web/src/api/client.ts`, `web/src/api/types.ts` | Start, rename, and picker requests |
| Verification | existing unit/contract/integration/component/E2E tests | Compatibility, atomicity, race, picker, UX, accessibility |

---

### Task 1: Optional Repository and Default Workspace

**Files:**
- Modify: `src/codeturn/domain/workspace.py`
- Modify: `src/codeturn/domain/session.py`
- Modify: `src/codeturn/adapters/workspace/snapshot.py`
- Modify: `src/codeturn/adapters/workspace/local_workspace.py`
- Test: `tests/unit/domain/test_session_turn.py`
- Test: `tests/integration/workspace/test_session_workspace.py`

**Interfaces:**
- Produces: `WorkspaceSpec.repository_ref: str | None`
- Produces: `create_workspace_session(...) -> AgentSession`
- Keeps: `create_project_session(...) -> AgentSession` as a compatibility wrapper
- Produces: `initialize_empty_snapshot(destination: Path) -> str`

- [ ] **Step 1: Write failing domain tests**

```python
def test_workspace_session_can_start_without_repository() -> None:
    session = create_workspace_session(
        session_id=SESSION_ID,
        title="Start from a blank workspace",
        repository_ref=None,
        base_commit="a" * 40,
        workspace_ref=workspace(),
        test_command=("python", "-m", "pytest", "-q"),
        created_at=NOW,
    )

    assert session.mode.value == "PROJECT"
    assert session.repository_ref is None
    assert session.workspace_ref == workspace()
    assert session.capability.value == "EDIT"
```

Expected production change: the current Workspace Session validator rejects this because it requires `repository_ref`.

- [ ] **Step 2: Run the domain test and verify failure**

Run: `uv run pytest tests/unit/domain/test_session_turn.py -q`

Expected: FAIL because `create_workspace_session` does not exist and PROJECT rejects no repository.

- [ ] **Step 3: Relax only Workspace Session binding**

```python
# domain/session.py
def create_workspace_session(
    *,
    session_id: UUID,
    title: str,
    repository_ref: str | None,
    base_commit: str,
    workspace_ref: WorkspaceRef,
    test_command: tuple[str, ...],
    allowed_paths: tuple[str, ...] = (),
    provider_profile: str = "default",
    created_at: datetime,
) -> AgentSession:
    return AgentSession(
        id=session_id,
        mode=SessionMode.PROJECT,
        title=title,
        repository_ref=repository_ref,
        base_commit=base_commit,
        workspace_ref=workspace_ref,
        allowed_paths=allowed_paths,
        test_command=test_command,
        provider_profile=provider_profile,
        created_at=created_at,
        updated_at=created_at,
    )
```

The PROJECT validator must require `base_commit`, `workspace_ref`, and `test_command`, but not `repository_ref`. Keep CHAT validation unchanged.

- [ ] **Step 4: Write failing empty-workspace integration test**

```python
def test_workspace_creates_empty_git_snapshot(tmp_path: Path) -> None:
    async def scenario() -> None:
        runtime = LocalWorkspaceRuntime(
            allowed_root=tmp_path / "sources",
            workspace_root=tmp_path / "workspaces",
            clock=lambda: NOW,
            id_factory=ids(),
        )
        workspace = await runtime.create(
            WorkspaceSpec(repository_ref=None)
        )
        handle = runtime.handle_for(workspace)

        assert handle.repo_root.is_dir()
        assert (handle.repo_root.parent / "tmp").is_dir()
        assert git(handle.repo_root, "rev-parse", "--verify", "HEAD")
        assert git(handle.repo_root, "status", "--porcelain") == ""

    asyncio.run(scenario())
```

- [ ] **Step 5: Implement empty snapshot initialization**

```python
# adapters/workspace/snapshot.py
def initialize_empty_snapshot(destination: Path) -> str:
    destination.mkdir(parents=True)
    run_git("init", "-b", "main", cwd=destination)
    run_git(
        "-c",
        "user.name=CodeTurn",
        "-c",
        "user.email=codeturn@example.invalid",
        "commit",
        "--allow-empty",
        "--no-gpg-sign",
        "-m",
        "Initialize CodeTurn workspace",
        cwd=destination,
    )
    return snapshot_commit(destination)
```

`LocalWorkspaceRuntime.create` creates `tmp/` itself. For `repository_ref is None`, initialize the empty snapshot; otherwise preserve `clone_snapshot`.

- [ ] **Step 6: Verify and commit**

Run:

```powershell
uv run pytest tests/unit/domain/test_session_turn.py tests/integration/workspace/test_session_workspace.py -q
uv run ruff check src tests
```

```powershell
git add src/codeturn/domain/session.py src/codeturn/domain/workspace.py src/codeturn/adapters/workspace/snapshot.py src/codeturn/adapters/workspace/local_workspace.py tests/unit/domain/test_session_turn.py tests/integration/workspace/test_session_workspace.py
git commit -m "[root] feat: 支持默认空工作区会话"
```

### Task 2: Atomic Session Start

**Files:**
- Modify: `src/codeturn/ports/session_store.py`
- Modify: `src/codeturn/adapters/database/session_store.py`
- Modify: `src/codeturn/application/event_projection.py`
- Modify: `src/codeturn/application/session_service.py`
- Modify: `src/codeturn/api/schemas.py`
- Modify: `src/codeturn/api/routes/sessions.py`
- Modify: `src/codeturn/api/projections.py`
- Test: `tests/component/application/test_start_session.py`
- Test: `tests/contract/test_session_api.py`
- Test: `tests/contract/test_session_openapi.py`

**Interfaces:**
- Produces: `SessionRepository.create_started_session(session, events, turn, user_message) -> None`
- Produces: `StartSessionResult(session: AgentSession, turn: AgentTurn)`
- Produces: `SessionService.start_session(...) -> StartSessionResult`
- Produces: `POST /api/v1/sessions/start -> StartSessionResponse`

- [ ] **Step 1: Write a failing atomic-start component test**

```python
async def test_start_session_persists_session_message_turn_and_events(
    service: SessionService,
    repository: InMemorySessionRepository,
) -> None:
    result = await service.start_session(
        title="检查默认工作区",
        repository_ref=None,
        test_command=("python", "-m", "pytest", "-q"),
        initial_message="请列出当前目录",
        idempotency_key="start-session-0001",
    )

    session = await repository.get_session(result.session.id)
    messages = await repository.list_messages(result.session.id)
    turns = await repository.list_turns(result.session.id)
    events = await repository.list_events(result.session.id)

    assert session is not None
    assert session.version == 2
    assert [message.content for message in messages] == ["请列出当前目录"]
    assert [turn.id for turn in turns] == [result.turn.id]
    assert [event.type.value for event in events] == [
        "SESSION_CREATED",
        "USER_MESSAGE_RECORDED",
        "TURN_QUEUED",
    ]
```

- [ ] **Step 2: Run the test and verify the method is missing**

Run: `uv run pytest tests/component/application/test_start_session.py -q`

Expected: FAIL because `start_session` does not exist.

- [ ] **Step 3: Add the repository transaction contract**

```python
async def create_started_session(
    self,
    session: AgentSession,
    events: tuple[SessionEvent, ...],
    turn: AgentTurn,
    user_message: Message,
) -> None: ...
```

The PostgreSQL implementation opens one `db.begin()` transaction and inserts the final Session projection, all initial Events, the Turn, and the first UserMessage. The in-memory implementation validates all IDs/sequences and commits the four projections under its lock.

- [ ] **Step 4: Implement `SessionService.start_session`**

Sequence layout:

```text
1 SESSION_CREATED
2 USER_MESSAGE_RECORDED
3 TURN_QUEUED
```

The final Session projection has `last_event_sequence=3`, `version=2`, and `active_turn_id=turn.id`. Workspace creation must occur before persistence and be destroyed if persistence fails. The method computes idempotency from all request fields, including `initial_message`.

- [ ] **Step 5: Expose the start endpoint**

```python
class StartSessionRequest(ApiModel):
    title: str = Field(min_length=1, max_length=200)
    repository_path: str | None = Field(default=None, max_length=1024)
    test_command: tuple[str, ...] = Field(
        default=("python", "-m", "pytest", "-q"),
        max_length=64,
    )
    initial_message: str = Field(min_length=1, max_length=200_000)
    provider_profile: str = Field(default="default", min_length=1, max_length=128)
```

`POST /sessions/start` returns HTTP 201 with the updated Session and Turn. Reuse `_repository_ref()` validation.

- [ ] **Step 6: Verify and commit**

Run:

```powershell
uv run pytest tests/component/application/test_start_session.py tests/contract/test_session_api.py tests/contract/test_session_openapi.py -q
uv run ruff check src tests
uv run ty check src/codeturn
```

```powershell
git add src/codeturn/ports/session_store.py src/codeturn/adapters/database/session_store.py src/codeturn/application/event_projection.py src/codeturn/application/session_service.py src/codeturn/api/schemas.py src/codeturn/api/routes/sessions.py src/codeturn/api/projections.py tests/component/application/test_start_session.py tests/contract/test_session_api.py tests/contract/test_session_openapi.py
git commit -m "[root] feat: 原子创建会话与首轮消息"
```

### Task 3: Automatic Titles and Manual Rename

**Files:**
- Modify: `src/codeturn/domain/enums.py`
- Create: `src/codeturn/application/session_titles.py`
- Modify: `src/codeturn/application/session_service.py`
- Modify: `src/codeturn/api/schemas.py`
- Modify: `src/codeturn/api/routes/sessions.py`
- Modify: `src/codeturn/composition.py`
- Test: `tests/unit/application/test_session_titles.py`
- Test: `tests/component/application/test_title_generation.py`
- Test: `tests/contract/test_session_api.py`
- Test: `tests/contract/test_session_openapi.py`

**Interfaces:**
- Produces: `EventType.SESSION_TITLE_UPDATED`
- Produces: `parse_generated_title(content: str) -> str | None`
- Produces: `SessionService.rename_session(session_id, title, expected_session_version, idempotency_key) -> AgentSession`
- Produces: `SessionService.wait_for_title_tasks() -> None`
- Produces: `PATCH /api/v1/sessions/{session_id}`

- [ ] **Step 1: Write failing title parser tests**

```python
def test_parse_generated_title_cleans_json() -> None:
    assert parse_generated_title(
        '{"title":"  修复登录\\n流程  "}'
    ) == "修复登录 流程"


def test_parse_generated_title_rejects_empty_or_invalid_values() -> None:
    assert parse_generated_title('{"title":"   "}') is None
    assert parse_generated_title("not json") is None
```

- [ ] **Step 2: Implement the title helper**

The helper parses JSON, strips paired quotes/whitespace, collapses whitespace, enforces a 40-character maximum, and returns `None` for invalid input.

- [ ] **Step 3: Write failing rename and race tests**

```python
async def test_manual_rename_prevents_older_auto_title(
    service: SessionService,
    title_provider: BlockingTitleProvider,
) -> None:
    started = await service.start_session(
        title="临时标题",
        repository_ref=None,
        test_command=("python", "-m", "pytest", "-q"),
        initial_message="修复登录流程",
        idempotency_key="start-race",
    )
    renamed = await service.rename_session(
        started.session.id,
        title="手动名称",
        expected_session_version=started.session.version,
        idempotency_key="rename-race",
    )
    title_provider.complete("自动名称")
    await service.wait_for_title_tasks()

    current = await service.get_session(started.session.id)
    assert current.title == renamed.title == "手动名称"
```

- [ ] **Step 4: Implement title generation**

Add `SessionService.title_provider` as an optional constructor dependency. The title prompt is:

```text
Generate one concise Chinese session title from the user's first message.
Return exactly {"title":"..."} with no markdown.
Use at most 24 Chinese characters.
```

The task starts only from `start_session`, after the transaction commits. It updates the Session with:

```text
old_title
title
source=AUTO
```

and appends `SESSION_TITLE_UPDATED`. Any Provider, parse, or concurrency error leaves the existing title.

Manual rename uses the same event with `source=MANUAL`. It checks `expected_session_version` before projecting the new title and appends one Event.

- [ ] **Step 5: Expose rename and test concurrency**

```python
class RenameSessionRequest(ApiModel):
    title: str = Field(min_length=1, max_length=200)
    expected_session_version: int = Field(gt=0)
```

Return 409 on stale versions. Verify manual-before-auto and auto-before-manual orders.

- [ ] **Step 6: Verify and commit**

Run:

```powershell
uv run pytest tests/unit/application/test_session_titles.py tests/component/application/test_title_generation.py tests/contract/test_session_api.py tests/contract/test_session_openapi.py -q
uv run ruff check src tests
uv run ty check src/codeturn
```

```powershell
git add src/codeturn/domain/enums.py src/codeturn/application/session_titles.py src/codeturn/application/session_service.py src/codeturn/api/schemas.py src/codeturn/api/routes/sessions.py src/codeturn/composition.py tests/unit/application/test_session_titles.py tests/component/application/test_title_generation.py tests/contract/test_session_api.py tests/contract/test_session_openapi.py
git commit -m "[root] feat: 增加自动标题与手动重命名"
```

### Task 4: Loopback Repository Picker

**Files:**
- Create: `src/codeturn/adapters/workspace/folder_picker.py`
- Create: `src/codeturn/api/routes/workspaces.py`
- Modify: `src/codeturn/api/app.py`
- Modify: `src/codeturn/composition.py`
- Test: `tests/unit/adapters/test_folder_picker.py`
- Test: `tests/contract/test_repository_picker_api.py`

**Interfaces:**
- Produces: `pick_windows_folder(initial_directory: Path) -> Path | None`
- Produces: `repository_relative_path(selected: Path, allowed_root: Path) -> str`
- Produces: `POST /api/v1/workspaces/pick-repository`

- [ ] **Step 1: Write failing path-validation tests**

```python
def test_repository_relative_path_requires_git_root_inside_allowed_root(
    tmp_path: Path,
) -> None:
    root = tmp_path / "projects"
    repo = root / "demo"
    repo.mkdir(parents=True)
    subprocess.run(["git", "init", "-b", "main"], cwd=repo, check=True)

    assert repository_relative_path(repo, root) == "demo"

    with pytest.raises(ValueError, match="outside allowed root"):
        repository_relative_path(tmp_path, root)
```

- [ ] **Step 2: Implement the Windows picker**

Run a short-lived PowerShell process with Windows Forms:

```powershell
Add-Type -AssemblyName System.Windows.Forms
$dialog = New-Object System.Windows.Forms.FolderBrowserDialog
$dialog.Description = "选择 CodeTurn 仓库"
$dialog.SelectedPath = "<allowed-root>"
$result = $dialog.ShowDialog()
if ($result -eq [System.Windows.Forms.DialogResult]::OK) {
  [Console]::Out.Write($dialog.SelectedPath)
}
```

Use `asyncio.create_subprocess_exec`, no shell interpolation for user input, and return `None` when stdout is empty.

- [ ] **Step 3: Add the local-only route**

```python
_picker_lock = asyncio.Lock()

@router.post("/pick-repository", response_model=PickRepositoryResponse)
async def pick_repository(request: Request) -> PickRepositoryResponse:
    ...
```

Reject non-loopback hosts with 403, concurrent calls with 409, and unavailable GUI with 503. Enforce a Git-root check with:

```text
git -C <selected> rev-parse --show-toplevel
```

Return `repository_path=selected.relative_to(allowed_root).as_posix()`.

- [ ] **Step 4: Inject a fake picker in API tests**

`create_app` accepts `repository_picker: Callable[[Path], Awaitable[Path | None]] | None` and stores it on `app.state`. Contract tests cover success, cancel, outside-root, non-Git, 403, and 409.

- [ ] **Step 5: Verify and commit**

Run:

```powershell
uv run pytest tests/unit/adapters/test_folder_picker.py tests/contract/test_repository_picker_api.py -q
uv run ruff check src tests
uv run ty check src/codeturn
```

```powershell
git add src/codeturn/adapters/workspace/folder_picker.py src/codeturn/api/routes/workspaces.py src/codeturn/api/app.py src/codeturn/composition.py tests/unit/adapters/test_folder_picker.py tests/contract/test_repository_picker_api.py
git commit -m "[root] feat: 增加本地仓库文件夹选择器"
```

### Task 5: New-Chat Composer, Draft, and Picker UI

**Files:**
- Create: `web/src/features/sessions/new-chat-draft.ts`
- Create: `web/src/features/sessions/session-title.ts`
- Modify: `web/src/api/client.ts`
- Modify: `web/src/api/types.ts`
- Modify: `web/src/features/sessions/SessionsPage.tsx`
- Modify: `web/src/features/sessions/SessionRail.tsx`
- Modify: `web/src/features/sessions/SessionIndex.tsx`
- Modify: `web/src/features/sessions/SessionHeader.tsx`
- Test: `web/tests/new-chat-draft.test.ts`
- Test: `web/tests/session-title.test.ts`
- Test: `web/tests/sessions-page.test.tsx`

**Interfaces:**
- Produces: `readNewChatDraft(): NewChatDraft`
- Produces: `writeNewChatDraft(draft: NewChatDraft): void`
- Produces: `clearNewChatDraft(): void`
- Produces: `fallbackSessionTitle(prompt: string): string`
- Produces: `startSession(input): Promise<StartSessionResponse>`
- Produces: `pickRepository(): Promise<PickRepositoryResponse>`

- [ ] **Step 1: Write failing draft and fallback tests**

```ts
it('restores prompt and repository from the single draft', () => {
  writeNewChatDraft({ prompt: '修复登录', repositoryPath: 'company/app' })
  expect(readNewChatDraft()).toEqual({
    prompt: '修复登录',
    repositoryPath: 'company/app',
  })
  clearNewChatDraft()
  expect(readNewChatDraft()).toEqual({ prompt: '', repositoryPath: null })
})

it('uses the first non-empty sentence for the temporary title', () => {
  expect(fallbackSessionTitle('  修复登录流程。然后补充测试。 ')).toBe(
    '修复登录流程',
  )
})
```

- [ ] **Step 2: Implement draft persistence and fallback title**

Use key `codeturn.new-chat-draft.v1`, tolerate invalid JSON, and cap restored prompt at the API limit. `fallbackSessionTitle` collapses whitespace, removes paired quotes, takes the first sentence, caps at 40 Unicode characters, and falls back to `新聊天`.

- [ ] **Step 3: Extend API types and client**

```ts
export function startSession(input: {
  title: string
  repository_path?: string
  test_command?: string[]
  initial_message: string
}): Promise<StartSessionResponse>

export function pickRepository(): Promise<PickRepositoryResponse>

export function renameSession(
  sessionId: string,
  input: { title: string; expected_session_version: number },
): Promise<SessionResponse>
```

- [ ] **Step 4: Rebuild `/sessions` as the single New Chat page**

- Heading and accessible label use `新聊天`.
- Remove all mode controls.
- Center the prompt composer in the remaining viewport.
- Add optional `选择仓库`, `更换`, and `清除`.
- On mount restore prompt and repository.
- Every change persists the draft.
- Picker button has pending text `正在选择`.
- Submit computes the fallback title and calls `startSession`.
- Success clears the draft and replaces navigation to `/sessions/:id`.
- Failure stays on the page, preserves draft, and shows an inline alert.
- Recent-session shortcuts remain below the composer only when sessions exist.

- [ ] **Step 5: Update labels for unified sessions**

- Sidebar entry: `新聊天`.
- Repository null sessions: `默认工作区`.
- Remove mode labels from history and header.
- Keep archived styling and every 44px target.

- [ ] **Step 6: Verify and commit**

Run:

```powershell
pnpm --dir web test -- tests/new-chat-draft.test.ts tests/session-title.test.ts tests/sessions-page.test.tsx
pnpm --dir web lint
pnpm --dir web build
```

```powershell
git add web/src/features/sessions/new-chat-draft.ts web/src/features/sessions/session-title.ts web/src/api/client.ts web/src/api/types.ts web/src/features/sessions/SessionsPage.tsx web/src/features/sessions/SessionRail.tsx web/src/features/sessions/SessionIndex.tsx web/src/features/sessions/SessionHeader.tsx web/tests/new-chat-draft.test.ts web/tests/session-title.test.ts web/tests/sessions-page.test.tsx
git commit -m "[root] feat: 收敛统一新聊天与草稿体验"
```

### Task 6: Rename Dialog and Live Title Refresh

**Files:**
- Create: `web/src/features/sessions/RenameSessionDialog.tsx`
- Modify: `web/src/features/sessions/SessionPage.tsx`
- Modify: `web/src/features/sessions/SessionHeader.tsx`
- Modify: `web/src/features/sessions/useSessionEventStream.ts`
- Test: `web/tests/rename-session-dialog.test.tsx`
- Test: `web/tests/session-chat.test.tsx`

**Interfaces:**
- Produces: `RenameSessionDialog({ session, open, onOpenChange, onRename, busy, error })`
- `SessionPage` owns the rename mutation and passes the current title from `sessionQuery.data`.

- [ ] **Step 1: Write failing rename dialog test**

```tsx
it('submits a trimmed Chinese title with the current version', async () => {
  const onRename = vi.fn()
  const user = userEvent.setup()
  render(
    <RenameSessionDialog
      session={session}
      open
      onOpenChange={vi.fn()}
      onRename={onRename}
      busy={false}
      error={null}
    />,
  )

  await user.clear(screen.getByRole('textbox', { name: '会话名称' }))
  await user.type(screen.getByRole('textbox', { name: '会话名称' }), '  修复登录  ')
  await user.click(screen.getByRole('button', { name: '保存名称' }))

  expect(onRename).toHaveBeenCalledWith('修复登录')
})
```

- [ ] **Step 2: Implement the dialog and header entry**

- Header shows a 44px pencil button with accessible name `重命名会话`.
- Dialog is controlled, Radix-based, and auto-focuses the input.
- Blank title disables `保存名称`.
- Error appears inside the dialog.
- Success closes and invalidates Session and session-list queries.
- Stale-version failure retains input and shows `会话已更新，请刷新后重试`.

- [ ] **Step 3: Refresh on title events**

In `SessionPage`, when the latest streamed event is `SESSION_TITLE_UPDATED`, invalidate:

```text
['session', sessionId]
['sessions']
```

Keep existing completion/failure invalidation unchanged.

- [ ] **Step 4: Verify and commit**

Run:

```powershell
pnpm --dir web test -- tests/rename-session-dialog.test.tsx tests/session-chat.test.tsx
pnpm --dir web lint
pnpm --dir web build
```

```powershell
git add web/src/features/sessions/RenameSessionDialog.tsx web/src/features/sessions/SessionPage.tsx web/src/features/sessions/SessionHeader.tsx web/src/features/sessions/useSessionEventStream.ts web/tests/rename-session-dialog.test.tsx web/tests/session-chat.test.tsx
git commit -m "[root] feat: 支持会话标题重命名与实时刷新"
```

### Task 7: End-to-End Regression and Release Gate

**Files:**
- Modify: `web/tests/e2e/session-workbench.spec.ts`
- Modify: `tests/contract/test_session_api.py`
- Modify: `tests/integration/workspace/test_session_workspace.py`

**Interfaces:**
- Consumes all prior tasks.
- Produces: end-to-end proof of unified new chat, draft restore, picker states, title update, rename, and legacy compatibility.

- [ ] **Step 1: Update E2E fixture and core flow**

Replace mode-switch setup with:

```ts
await page.goto('/sessions')
await page.getByRole('textbox', { name: '首条消息' }).fill('检查仓库结构')
await page.getByRole('button', { name: '开始会话' }).click()
await expect(page).toHaveURL(/\/sessions\/[0-9a-f-]+$/)
```

Assert the first message appears, the composer is at the bottom, the session appears in history, and no mode control exists.

- [ ] **Step 2: Add draft and picker tests**

- Enter prompt, select a fake repository through the route-mocked picker, navigate away, return to `新聊天`, and assert both values restore.
- Mock picker cancellation and assert the previous repository remains.
- Mock picker error and assert an inline Chinese error.
- Successful start clears localStorage.

- [ ] **Step 3: Add title and rename tests**

- Mock `SESSION_TITLE_UPDATED(source=AUTO)` through the session detail query/SSE fixture and assert header/history update.
- Open rename dialog, save a new name, and assert both header and history update.
- Submit a stale version and assert the inline conflict message.
- Open an old CHAT fixture and prove rename still works.

- [ ] **Step 4: Preserve all existing accessibility and responsive checks**

Keep the 1440, 1024, 768, 390, 320 light/dark axe matrix. Add the New Chat page at 390 and 320 to the matrix or screenshot set. Assert no horizontal overflow and all controls are at least 44px.

- [ ] **Step 5: Run the full gate**

```powershell
uv run pytest tests/unit tests/contract tests/component -q
uv run pytest tests/integration -q -m integration
uv run ruff check src tests
uv run ty check src/codeturn
uv run pyright --pythonpath .venv\Scripts\python.exe src/codeturn
uv run lint-imports
uv run alembic check
pnpm --dir web lint
pnpm --dir web test
pnpm --dir web build
pnpm --dir web test:e2e
git diff --check
```

- [ ] **Step 6: Commit final verification**

```powershell
git add web/tests/e2e/session-workbench.spec.ts tests/contract/test_session_api.py tests/integration/workspace/test_session_workspace.py
git commit -m "[root] test: 验证统一新聊天与自动命名"
```

## Spec Coverage Review

| Spec area | Plan coverage |
|---|---|
| Single New Chat flow | Task 5 and Task 7 |
| Prompt/repository draft restoration | Task 5 and Task 7 |
| Optional repository and default Workspace | Task 1 |
| Atomic Session + first message + Turn | Task 2 |
| Automatic model title and fallback | Task 3 and Task 6 |
| Manual rename with version conflict | Task 3 and Task 6 |
| Native local repository picker | Task 4 and Task 5 |
| Old CHAT data compatibility | Tasks 1, 3, 6, 7 |
| Chinese UI and responsive/axe | Tasks 5, 6, 7 |
| Security and loopback restrictions | Task 4 and Task 7 |
