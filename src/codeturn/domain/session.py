from datetime import datetime
from uuid import UUID

from pydantic import Field, computed_field, model_validator

from codeturn.domain.base import DomainModel
from codeturn.domain.enums import Capability, SessionMode, SessionStatus
from codeturn.domain.errors import InvalidTransition
from codeturn.domain.workspace import WorkspaceRef


class AgentSession(DomainModel):
    id: UUID
    mode: SessionMode
    title: str = Field(min_length=1, max_length=200)
    repository_ref: str | None = Field(default=None, max_length=1024)
    base_commit: str | None = Field(default=None, max_length=128)
    workspace_ref: WorkspaceRef | None = None
    allowed_paths: tuple[str, ...] = Field(default=(), max_length=1000)
    test_command: tuple[str, ...] = Field(default=(), max_length=64)
    provider_profile: str = Field(default="default", min_length=1, max_length=128)
    status: SessionStatus = SessionStatus.ACTIVE
    active_turn_id: UUID | None = None
    session_context_artifact_id: UUID | None = None
    last_event_sequence: int = Field(default=0, ge=0)
    version: int = Field(default=1, gt=0)
    created_at: datetime
    updated_at: datetime

    @model_validator(mode="after")
    def validate_mode_binding(self) -> AgentSession:
        if self.updated_at < self.created_at:
            raise ValueError("updated_at cannot precede created_at")
        if self.mode is SessionMode.CHAT:
            if (
                any(
                    value is not None
                    for value in (self.repository_ref, self.base_commit, self.workspace_ref)
                )
                or self.allowed_paths
                or self.test_command
            ):
                raise ValueError("chat session cannot bind a repository or workspace")
        else:
            if not self.base_commit or self.workspace_ref is None:
                raise ValueError("workspace session requires commit and workspace")
            if not self.test_command:
                raise ValueError("workspace session requires a test command")
            if self.base_commit != self.workspace_ref.base_commit:
                raise ValueError("session and workspace base commits must match")
        return self

    @computed_field
    @property
    def capability(self) -> Capability:
        return Capability.EDIT if self.mode is SessionMode.PROJECT else Capability.CHAT


def create_chat_session(*, session_id: UUID, title: str, created_at: datetime) -> AgentSession:
    return AgentSession(
        id=session_id,
        mode=SessionMode.CHAT,
        title=title,
        created_at=created_at,
        updated_at=created_at,
    )


def create_project_session(
    *,
    session_id: UUID,
    title: str,
    repository_ref: str,
    base_commit: str,
    workspace_ref: WorkspaceRef,
    test_command: tuple[str, ...],
    allowed_paths: tuple[str, ...] = (),
    provider_profile: str = "default",
    created_at: datetime,
) -> AgentSession:
    return create_workspace_session(
        session_id=session_id,
        title=title,
        repository_ref=repository_ref,
        base_commit=base_commit,
        workspace_ref=workspace_ref,
        test_command=test_command,
        allowed_paths=allowed_paths,
        provider_profile=provider_profile,
        created_at=created_at,
    )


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


def transition_session(
    session: AgentSession,
    target: SessionStatus,
    *,
    at: datetime,
    expected_version: int,
) -> AgentSession:
    if expected_version != session.version:
        raise InvalidTransition("session version conflict")
    if at < session.updated_at:
        raise InvalidTransition("updated_at cannot move backwards")
    allowed = {
        SessionStatus.ACTIVE: {SessionStatus.ARCHIVED},
        SessionStatus.ARCHIVED: {SessionStatus.ACTIVE},
    }
    if target not in allowed[session.status]:
        raise InvalidTransition(f"session cannot transition from {session.status} to {target}")
    return session.model_copy(
        update={
            "status": target,
            "updated_at": at,
            "version": session.version + 1,
        }
    )
