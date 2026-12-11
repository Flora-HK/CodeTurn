import asyncio
from datetime import UTC, datetime
from uuid import UUID

import pytest

from codeturn.application.event_projection import InMemorySessionRepository
from codeturn.application.memory_policy import MemoryAdmissionDenied
from codeturn.application.memory_service import MemoryService
from codeturn.domain.enums import EventType
from codeturn.domain.errors import MemoryNotFound
from codeturn.domain.event import SessionEvent
from codeturn.domain.memory import (
    MemoryKind,
    MemoryRecord,
    MemorySearchHit,
    MemorySourceKind,
    MemoryStatus,
    MemoryVerification,
)
from codeturn.domain.session import AgentSession, create_chat_session

NOW = datetime(2026, 12, 11, 17, tzinfo=UTC)
SESSION_ID = UUID(int=101_001)
SOURCE_EVENT_ID = UUID(int=101_002)


class AtomicMemoryStore:
    def __init__(self, repository: InMemorySessionRepository) -> None:
        self.repository = repository
        self.records: dict[UUID, MemoryRecord] = {}
        self.atomic_calls = 0

    async def put(self, record: MemoryRecord) -> MemoryRecord:
        self.records[record.memory_id] = record
        return record

    async def get(self, memory_id: UUID) -> MemoryRecord | None:
        return self.records.get(memory_id)

    async def search(
        self,
        query: str,
        *,
        namespace: str,
        limit: int = 10,
    ) -> tuple[MemorySearchHit, ...]:
        terms = query.casefold()
        return tuple(
            MemorySearchHit(record=record, score=1.0)
            for record in self.records.values()
            if record.namespace == namespace
            and record.status is MemoryStatus.ADMITTED
            and terms in record.content.casefold()
        )[:limit]

    async def revoke(self, memory_id: UUID, *, at: datetime) -> MemoryRecord:
        record = self.records[memory_id].model_copy(
            update={"status": MemoryStatus.REVOKED, "updated_at": at}
        )
        self.records[memory_id] = record
        return record

    async def put_with_event(
        self,
        record: MemoryRecord,
        *,
        session: AgentSession,
        event: SessionEvent,
    ) -> None:
        self.atomic_calls += 1
        await self.repository.apply_event(
            event,
            expected_sequence=session.last_event_sequence - 1,
            session=session,
        )
        self.records[record.memory_id] = record

    async def revoke_with_event(
        self,
        memory_id: UUID,
        *,
        at: datetime,
        session: AgentSession,
        event: SessionEvent,
    ) -> MemoryRecord:
        self.atomic_calls += 1
        await self.repository.apply_event(
            event,
            expected_sequence=session.last_event_sequence - 1,
            session=session,
        )
        return await self.revoke(memory_id, at=at)


class Clock:
    def __init__(self) -> None:
        self.value = NOW

    def __call__(self) -> datetime:
        return self.value


def ids():
    values = iter(
        (
            UUID(int=102_001),
            UUID(int=102_002),
            UUID(int=102_003),
            UUID(int=102_004),
            UUID(int=102_005),
            UUID(int=102_006),
        )
    )
    return lambda: next(values)


async def seeded_service(
    event_type: EventType = EventType.USER_MESSAGE_RECORDED,
    *,
    content: str = "The public API must remain stable.",
) -> tuple[MemoryService, AtomicMemoryStore, AgentSession]:
    repository = InMemorySessionRepository()
    source_event = SessionEvent(
        event_id=SOURCE_EVENT_ID,
        session_id=SESSION_ID,
        sequence=1,
        type=event_type,
        created_at=NOW,
        payload={"content": content},
    )
    session = create_chat_session(
        session_id=SESSION_ID,
        title="Memory source",
        created_at=NOW,
    ).model_copy(update={"last_event_sequence": 1})
    await repository.create_session(session, source_event)
    store = AtomicMemoryStore(repository)
    service = MemoryService(
        store=store,
        repository=repository,
        clock=Clock(),
        id_factory=ids(),
    )
    return service, store, session


def test_temporary_session_instruction_is_rejected() -> None:
    async def scenario() -> None:
        service, store, _ = await seeded_service()

        with pytest.raises(MemoryAdmissionDenied, match="current-session"):
            await service.admit(
                namespace="user/local-operator",
                kind=MemoryKind.PROJECT_FACT,
                content="Do not create files in this session.",
                source_kind=MemorySourceKind.EXPLICIT_USER,
                source_event_ids=(SOURCE_EVENT_ID,),
            )

        assert store.records == {}

    asyncio.run(scenario())


def test_project_namespace_is_closed_until_stable_project_identity() -> None:
    async def scenario() -> None:
        service, store, _ = await seeded_service()

        with pytest.raises(MemoryAdmissionDenied, match="project identity"):
            await service.admit(
                namespace="project/codeturn",
                kind=MemoryKind.PROJECT_FACT,
                content="The parser owns canonicalization.",
                source_kind=MemorySourceKind.EXPLICIT_USER,
                source_event_ids=(SOURCE_EVENT_ID,),
            )

        assert store.records == {}

    asyncio.run(scenario())


def test_unknown_source_event_is_rejected() -> None:
    async def scenario() -> None:
        service, store, _ = await seeded_service()

        with pytest.raises(MemoryAdmissionDenied, match="source event"):
            await service.admit(
                namespace="user/local-operator",
                kind=MemoryKind.PROJECT_FACT,
                content="The public API must remain stable.",
                source_kind=MemorySourceKind.EXPLICIT_USER,
                source_event_ids=(UUID(int=999_999),),
            )

        assert store.records == {}

    asyncio.run(scenario())


def test_credential_like_content_is_rejected() -> None:
    async def scenario() -> None:
        service, store, _ = await seeded_service(
            EventType.APPROVAL_GRANTED,
            content="Use password=not-a-real-secret for the fixture.",
        )

        with pytest.raises(MemoryAdmissionDenied, match="credentials"):
            await service.admit(
                namespace="user/local-operator",
                kind=MemoryKind.REFERENCE,
                content="Use password=not-a-real-secret for the fixture.",
                source_kind=MemorySourceKind.OPERATOR,
                source_event_ids=(SOURCE_EVENT_ID,),
            )

        assert store.records == {}

    asyncio.run(scenario())


def test_assistant_message_cannot_be_used_as_memory_evidence() -> None:
    async def scenario() -> None:
        service, store, _ = await seeded_service(
            EventType.ASSISTANT_MESSAGE_RECORDED
        )

        with pytest.raises(MemoryAdmissionDenied, match="assistant messages"):
            await service.admit(
                namespace="user/local-operator",
                kind=MemoryKind.PROJECT_FACT,
                content="The API is stable.",
                source_kind=MemorySourceKind.OPERATOR,
                source_event_ids=(SOURCE_EVENT_ID,),
            )

        assert store.records == {}

    asyncio.run(scenario())


def test_admission_is_source_anchored_and_records_an_audit_event() -> None:
    async def scenario() -> None:
        service, store, _ = await seeded_service()

        record = await service.admit(
            namespace="user/local-operator",
            kind=MemoryKind.PROJECT_FACT,
            content="The public API must remain stable.",
            source_kind=MemorySourceKind.EXPLICIT_USER,
            source_event_ids=(SOURCE_EVENT_ID,),
        )

        events = await service.repository.list_events(SESSION_ID)
        session = await service.repository.get_session(SESSION_ID)
        assert record.source_event_ids == (SOURCE_EVENT_ID,)
        assert len(record.content_hash) == 64
        assert len(record.source_hashes[0]) == 64
        assert record.verification is MemoryVerification.USER_CONFIRMED
        assert store.atomic_calls == 1
        assert [event.type for event in events] == [
            EventType.USER_MESSAGE_RECORDED,
            EventType.MEMORY_ADMITTED,
        ]
        assert "content" not in events[-1].payload
        assert session is not None
        assert session.last_event_sequence == 2
        assert session.version == 2

    asyncio.run(scenario())


def test_revoke_hides_memory_and_records_an_audit_event() -> None:
    async def scenario() -> None:
        service, store, _ = await seeded_service()
        record = await service.admit(
            namespace="user/local-operator",
            kind=MemoryKind.PROJECT_FACT,
            content="The public API must remain stable.",
            source_kind=MemorySourceKind.EXPLICIT_USER,
            source_event_ids=(SOURCE_EVENT_ID,),
        )

        revoked = await service.revoke(
            record.memory_id,
            expected_namespace="user/local-operator",
        )
        hits = await service.search(
            "API",
            namespace="user/local-operator",
        )
        events = await service.repository.list_events(SESSION_ID)

        assert revoked.status is MemoryStatus.REVOKED
        assert hits == ()
        assert store.atomic_calls == 2
        assert [event.type for event in events] == [
            EventType.USER_MESSAGE_RECORDED,
            EventType.MEMORY_ADMITTED,
            EventType.MEMORY_REVOKED,
        ]

    asyncio.run(scenario())


def test_verified_evidence_requires_a_future_verifier_authority() -> None:
    async def scenario() -> None:
        service, _, _ = await seeded_service(EventType.OBSERVATION_RECORDED)

        with pytest.raises(MemoryAdmissionDenied, match="verifier"):
            await service.admit(
                namespace="user/local-operator",
                kind=MemoryKind.PROJECT_FACT,
                content="The parser owns canonicalization.",
                source_kind=MemorySourceKind.VERIFIED_EVIDENCE,
                source_event_ids=(SOURCE_EVENT_ID,),
            )

    asyncio.run(scenario())


def test_operator_source_requires_operator_authority_event() -> None:
    async def scenario() -> None:
        service, store, _ = await seeded_service()

        with pytest.raises(MemoryAdmissionDenied, match="operator"):
            await service.admit(
                namespace="user/local-operator",
                kind=MemoryKind.PROJECT_FACT,
                content="The public API must remain stable.",
                source_kind=MemorySourceKind.OPERATOR,
                source_event_ids=(SOURCE_EVENT_ID,),
            )

        assert store.records == {}

    asyncio.run(scenario())


def test_explicit_user_content_must_be_directly_supported_by_source() -> None:
    async def scenario() -> None:
        service, store, _ = await seeded_service()

        with pytest.raises(MemoryAdmissionDenied, match="directly supported"):
            await service.admit(
                namespace="user/local-operator",
                kind=MemoryKind.PROJECT_FACT,
                content="The parser owns canonicalization.",
                source_kind=MemorySourceKind.EXPLICIT_USER,
                source_event_ids=(SOURCE_EVENT_ID,),
            )

        assert store.records == {}

    asyncio.run(scenario())


def test_temporary_marker_in_source_event_is_rejected() -> None:
    async def scenario() -> None:
        service, store, _ = await seeded_service(
            content="Do not create files in this session.",
        )

        with pytest.raises(MemoryAdmissionDenied, match="current-session"):
            await service.admit(
                namespace="user/local-operator",
                kind=MemoryKind.PROJECT_FACT,
                content="Do not create files in this session.",
                source_kind=MemorySourceKind.EXPLICIT_USER,
                source_event_ids=(SOURCE_EVENT_ID,),
            )

        assert store.records == {}

    asyncio.run(scenario())


def test_secret_marker_in_source_event_is_rejected() -> None:
    async def scenario() -> None:
        service, store, _ = await seeded_service(
            content="Use token=not-a-real-secret for this fixture.",
        )

        with pytest.raises(MemoryAdmissionDenied, match="credentials"):
            await service.admit(
                namespace="user/local-operator",
                kind=MemoryKind.REFERENCE,
                content="Use token=not-a-real-secret for this fixture.",
                source_kind=MemorySourceKind.EXPLICIT_USER,
                source_event_ids=(SOURCE_EVENT_ID,),
            )

        assert store.records == {}

    asyncio.run(scenario())


def test_revoke_rejects_cross_namespace_record_without_audit_event() -> None:
    async def scenario() -> None:
        service, store, _ = await seeded_service()
        record = await service.admit(
            namespace="user/local-operator",
            kind=MemoryKind.PROJECT_FACT,
            content="The public API must remain stable.",
            source_kind=MemorySourceKind.EXPLICIT_USER,
            source_event_ids=(SOURCE_EVENT_ID,),
        )
        store.records[record.memory_id] = record.model_copy(
            update={"namespace": "user/operator-b"}
        )
        calls_before = store.atomic_calls

        with pytest.raises(MemoryNotFound):
            await service.revoke(
                record.memory_id,
                expected_namespace="user/local-operator",
            )

        events = await service.repository.list_events(SESSION_ID)
        assert store.atomic_calls == calls_before
        assert events[-1].type is EventType.MEMORY_ADMITTED

    asyncio.run(scenario())
