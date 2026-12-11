from typing import cast

from codeturn.domain.enums import EventType
from codeturn.domain.event import SessionEvent
from codeturn.domain.memory import (
    MemoryRecord,
    MemorySensitivity,
    MemorySourceKind,
    MemoryStatus,
    MemoryVerification,
)

TEMPORARY_MARKERS = (
    "this session",
    "current session",
    "this turn",
    "本次会话",
    "当前任务",
    "暂时",
)
SECRET_MARKERS = (
    "api_key=",
    "authorization:",
    "password=",
    "token=",
)


class MemoryAdmissionDenied(ValueError):
    pass


class MemoryPolicy:
    def validate(
        self,
        record: MemoryRecord,
        *,
        source_events: tuple[SessionEvent, ...],
    ) -> MemoryRecord:
        if record.namespace.startswith("project/"):
            raise MemoryAdmissionDenied(
                "project memory is closed until a stable project identity exists"
            )
        if not record.namespace.startswith("user/"):
            raise MemoryAdmissionDenied(
                "only the current operator user namespace is supported"
            )

        content = record.content.casefold()
        if any(marker in content for marker in TEMPORARY_MARKERS):
            raise MemoryAdmissionDenied(
                "current-session instructions cannot be admitted into persistent memory"
            )
        if any(marker in content for marker in SECRET_MARKERS):
            raise MemoryAdmissionDenied(
                "memory content appears to contain credentials"
            )
        if record.sensitivity is MemorySensitivity.SENSITIVE:
            raise MemoryAdmissionDenied(
                "sensitive records cannot be admitted in B02"
            )
        if record.status is not MemoryStatus.ADMITTED:
            raise MemoryAdmissionDenied("only admitted records can be stored")

        source_texts = tuple(
            normalized
            for event in source_events
            for value in _payload_strings(event.payload)
            for normalized in (_normalize(value),)
            if normalized
        )
        if any(
            marker in source_text
            for marker in TEMPORARY_MARKERS
            for source_text in source_texts
        ):
            raise MemoryAdmissionDenied(
                "source evidence contains a current-session instruction"
            )
        if any(
            marker in source_text
            for marker in SECRET_MARKERS
            for source_text in source_texts
        ):
            raise MemoryAdmissionDenied(
                "source evidence appears to contain credentials"
            )

        if record.source_kind is MemorySourceKind.EXPLICIT_USER:
            user_texts = tuple(
                normalized
                for event in source_events
                if event.type is EventType.USER_MESSAGE_RECORDED
                for value in _payload_strings(event.payload)
                for normalized in (_normalize(value),)
                if normalized
            )
            if not any(_normalize(record.content) in text for text in user_texts):
                raise MemoryAdmissionDenied(
                    "memory content is not directly supported by source evidence"
                )

        expected_verification = {
            MemorySourceKind.EXPLICIT_USER: MemoryVerification.USER_CONFIRMED,
            MemorySourceKind.OPERATOR: MemoryVerification.OPERATOR_APPROVED,
            MemorySourceKind.VERIFIED_EVIDENCE: MemoryVerification.VERIFIED,
        }[record.source_kind]
        if record.verification is not expected_verification:
            raise MemoryAdmissionDenied(
                "memory verification does not match its source kind"
            )
        return record


def _payload_strings(value: object) -> tuple[str, ...]:
    if isinstance(value, str):
        return (value,)
    if isinstance(value, dict):
        mapping = cast(dict[object, object], value)
        return tuple(
            item
            for child in mapping.values()
            for item in _payload_strings(child)
        )
    if isinstance(value, (list, tuple)):
        items = cast(list[object] | tuple[object, ...], value)
        return tuple(
            item
            for child in items
            for item in _payload_strings(child)
        )
    return ()


def _normalize(value: str) -> str:
    return " ".join(value.casefold().split())
