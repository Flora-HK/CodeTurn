import hashlib
from collections.abc import Callable
from datetime import UTC, datetime
from uuid import UUID

from codeturn.application.memory_policy import MemoryAdmissionDenied, MemoryPolicy
from codeturn.domain.enums import EventType
from codeturn.domain.errors import MemoryNotFound
from codeturn.domain.event import SessionEvent
from codeturn.domain.memory import (
    MemoryKind,
    MemoryRecord,
    MemorySearchHit,
    MemorySensitivity,
    MemorySourceKind,
    MemoryStatus,
    MemoryVerification,
)
from codeturn.domain.session import AgentSession
from codeturn.ports.memory_store import MemoryStore
from codeturn.ports.session_store import SessionRepository


class MemoryService:
    def __init__(
        self,
        *,
        store: MemoryStore,
        repository: SessionRepository,
        clock: Callable[[], datetime],
        id_factory: Callable[[], UUID],
        policy: MemoryPolicy | None = None,
    ) -> None:
        self.store = store
        self.repository = repository
        self._clock = clock
        self._id_factory = id_factory
        self._policy = policy or MemoryPolicy()

    async def admit(
        self,
        *,
        namespace: str,
        kind: MemoryKind,
        content: str,
        source_kind: MemorySourceKind,
        source_event_ids: tuple[UUID, ...],
    ) -> MemoryRecord:
        source_events = await self._load_source_events(source_event_ids)
        _validate_source_kinds(source_events, source_kind)
        session = await self.repository.get_session(source_events[0].session_id)
        if session is None:
            raise MemoryAdmissionDenied("source session was not found")

        now = self._utc_now()
        record = MemoryRecord(
            memory_id=self._id_factory(),
            revision=1,
            namespace=namespace,
            kind=kind,
            content=content,
            content_hash=_sha256(content.encode("utf-8")),
            source_kind=source_kind,
            source_event_ids=source_event_ids,
            source_artifact_ids=(),
            source_hashes=tuple(
                _sha256(event.model_dump_json(exclude_none=True).encode("utf-8"))
                for event in source_events
            ),
            valid_from=now,
            valid_to=None,
            supersedes=(),
            superseded_by=None,
            verification=_verification_for(source_kind),
            sensitivity=MemorySensitivity.PROJECT_PRIVATE,
            status=MemoryStatus.ADMITTED,
            created_at=now,
            updated_at=now,
        )
        validated = self._policy.validate(
            record,
            source_events=source_events,
        )
        event = self._memory_event(
            EventType.MEMORY_ADMITTED,
            validated,
            session=session,
            at=now,
        )
        updated_session = _session_after_event(session, event, at=now)
        await self.store.put_with_event(
            validated,
            session=updated_session,
            event=event,
        )
        return validated

    async def search(
        self,
        query: str,
        *,
        namespace: str,
        limit: int = 10,
    ) -> tuple[MemorySearchHit, ...]:
        return await self.store.search(
            query,
            namespace=namespace,
            limit=limit,
        )

    async def revoke(
        self,
        memory_id: UUID,
        *,
        expected_namespace: str,
    ) -> MemoryRecord:
        record = await self.store.get(memory_id)
        if record is None or record.namespace != expected_namespace:
            raise MemoryNotFound(f"memory was not found: {memory_id}")
        if record.status is MemoryStatus.REVOKED:
            return record

        source_events = await self._load_source_events(record.source_event_ids)
        session = await self.repository.get_session(source_events[0].session_id)
        if session is None:
            raise MemoryAdmissionDenied("source session was not found")
        now = self._utc_now()
        revoked = record.model_copy(
            update={"status": MemoryStatus.REVOKED, "updated_at": now}
        )
        event = self._memory_event(
            EventType.MEMORY_REVOKED,
            revoked,
            session=session,
            at=now,
        )
        updated_session = _session_after_event(session, event, at=now)
        return await self.store.revoke_with_event(
            memory_id,
            at=now,
            session=updated_session,
            event=event,
        )

    async def _load_source_events(
        self,
        source_event_ids: tuple[UUID, ...],
    ) -> tuple[SessionEvent, ...]:
        if not source_event_ids:
            raise MemoryAdmissionDenied("source event is required")
        events: list[SessionEvent] = []
        for event_id in source_event_ids:
            event = await self.repository.get_event(event_id)
            if event is None:
                raise MemoryAdmissionDenied(
                    f"source event was not found: {event_id}"
                )
            events.append(event)
        if len({event.session_id for event in events}) != 1:
            raise MemoryAdmissionDenied(
                "source events must belong to one session"
            )
        return tuple(events)

    def _memory_event(
        self,
        event_type: EventType,
        record: MemoryRecord,
        *,
        session: AgentSession,
        at: datetime,
    ) -> SessionEvent:
        return SessionEvent(
            event_id=self._id_factory(),
            session_id=session.id,
            turn_id=None,
            sequence=session.last_event_sequence + 1,
            type=event_type,
            created_at=at,
            payload=_memory_metadata(record),
            causation_id=record.source_event_ids[0],
        )

    def _utc_now(self) -> datetime:
        value = self._clock()
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("memory clock must return a timezone-aware datetime")
        return value.astimezone(UTC)


def _verification_for(source_kind: MemorySourceKind) -> MemoryVerification:
    return {
        MemorySourceKind.EXPLICIT_USER: MemoryVerification.USER_CONFIRMED,
        MemorySourceKind.OPERATOR: MemoryVerification.OPERATOR_APPROVED,
        MemorySourceKind.VERIFIED_EVIDENCE: MemoryVerification.VERIFIED,
    }[source_kind]


def _validate_source_kinds(
    events: tuple[SessionEvent, ...],
    source_kind: MemorySourceKind,
) -> None:
    event_types = {event.type for event in events}
    if EventType.ASSISTANT_MESSAGE_RECORDED in event_types:
        raise MemoryAdmissionDenied(
            "assistant messages cannot be admitted as memory evidence"
        )
    if source_kind is MemorySourceKind.VERIFIED_EVIDENCE:
        raise MemoryAdmissionDenied(
            "verified-evidence memory requires a future verifier authority"
        )
    if (
        source_kind is MemorySourceKind.EXPLICIT_USER
        and EventType.USER_MESSAGE_RECORDED not in event_types
    ):
        raise MemoryAdmissionDenied(
            "explicit-user memory requires a user-message source event"
        )
    if (
        source_kind is MemorySourceKind.OPERATOR
        and not event_types.intersection(
            {
                EventType.DECISION_RECORDED,
                EventType.POLICY_DECIDED,
                EventType.APPROVAL_GRANTED,
            }
        )
    ):
        raise MemoryAdmissionDenied(
            "operator memory requires operator-authority evidence"
        )


def _session_after_event(
    session: AgentSession,
    event: SessionEvent,
    *,
    at: datetime,
) -> AgentSession:
    return session.model_copy(
        update={
            "last_event_sequence": event.sequence,
            "version": session.version + 1,
            "updated_at": max(at, session.updated_at),
        }
    )


def _memory_metadata(record: MemoryRecord) -> dict[str, object]:
    return {
        "memory_id": str(record.memory_id),
        "namespace": record.namespace,
        "kind": record.kind.value,
        "status": record.status.value,
        "source_event_ids": [
            str(event_id)
            for event_id in record.source_event_ids
        ],
        "revision": record.revision,
        "updated_at": record.updated_at.isoformat(),
    }


def _sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()
