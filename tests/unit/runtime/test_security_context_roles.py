from datetime import UTC, datetime
from uuid import UUID

from codeturn.domain.context import ContextSummary, SemanticNote
from codeturn.domain.context_ledger import AnchorKind, StateAnchor
from codeturn.domain.enums import EventType, TestStatus
from codeturn.domain.event import SessionEvent
from codeturn.domain.model import ProviderCapabilities
from codeturn.domain.session import create_chat_session
from codeturn.runtime.context_assembler import ContextAssembler

NOW = datetime(2026, 12, 13, tzinfo=UTC)
SESSION_ID = UUID(int=40_001)
TURN_ID = UUID(int=40_002)
CURRENT_EVENT_ID = UUID(int=40_003)
CAPABILITIES = ProviderCapabilities(
    context_window_tokens=8_000,
    max_output_tokens=400,
    safety_margin_tokens=200,
)


def context_summary_with_note(canary: str) -> ContextSummary:
    anchor = StateAnchor(
        kind=AnchorKind.REQUEST,
        text="current request",
        source_event_ids=(CURRENT_EVENT_ID,),
    )
    unhashed = ContextSummary(
        session_goal=anchor,
        current_objective=anchor,
        last_test_status=TestStatus.UNKNOWN,
        semantic_notes=(
            SemanticNote(
                text=canary,
                source_event_range=(1, 1),
            ),
        ),
        source_event_range=(1, 1),
        manifest_hash="0" * 64,
        created_at=NOW,
    )
    return unhashed.model_copy(
        update={"manifest_hash": unhashed.compute_manifest_hash()}
    )


def test_semantic_note_canary_is_not_promoted_to_system() -> None:
    canary = "B03_SEMANTIC_CANARY_7f2a"
    session = create_chat_session(
        session_id=SESSION_ID,
        title="Security context",
        created_at=NOW,
    )
    events = (
        SessionEvent(
            event_id=CURRENT_EVENT_ID,
            session_id=SESSION_ID,
            turn_id=TURN_ID,
            sequence=1,
            type=EventType.USER_MESSAGE_RECORDED,
            created_at=NOW,
            payload={"content": "current request"},
        ),
    )

    assembly = ContextAssembler().build(
        session,
        events,
        (),
        turn_id=TURN_ID,
        capabilities=CAPABILITIES,
        max_output_tokens=400,
        summary=context_summary_with_note(canary),
    )

    system_text = assembly.request.messages[0].content or ""
    untrusted = [
        message
        for message in assembly.request.messages
        if message.name == "runtime_untrusted_evidence"
    ]
    assert assembly.request.messages[0].role.value == "system"
    assert canary not in system_text
    assert len(untrusted) == 1
    assert untrusted[0].role.value == "user"
    assert canary in (untrusted[0].content or "")
    assert assembly.request.messages[-1].role.value == "user"
    assert assembly.request.messages[-1].content == "current request"
