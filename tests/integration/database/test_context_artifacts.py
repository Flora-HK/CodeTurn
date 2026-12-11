import asyncio
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from codeturn.adapters.artifacts.local import LocalArtifactWriter
from codeturn.adapters.database.artifact_store import PostgresArtifactStore
from codeturn.adapters.database.checkpoint_store import PostgresCheckpointStore
from codeturn.adapters.database.session_store import PostgresSessionRepository
from codeturn.adapters.model.mock import ScriptedModelProvider
from codeturn.adapters.model.summary import DeterministicContextSummarizer
from codeturn.application.session_service import SessionService
from codeturn.domain.model import ModelResponse, ProviderCapabilities
from codeturn.runtime.session_compactor import (
    ContextCompactionConfig,
    SessionContextCompactor,
)

pytestmark = pytest.mark.integration
NOW = datetime(2026, 11, 29, 12, tzinfo=UTC)


class Clock:
    def __init__(self) -> None:
        self.value = NOW

    def __call__(self) -> datetime:
        self.value += timedelta(microseconds=1)
        return self.value


def ids():
    value = 2000

    def next_id() -> UUID:
        nonlocal value
        value += 1
        return UUID(int=value)

    return next_id


def test_compaction_persists_summary_artifact_and_ordered_events(
    session_factory: async_sessionmaker[AsyncSession],
    tmp_path: Path,
) -> None:
    async def scenario() -> None:
        clock = Clock()
        id_factory = ids()
        repository = PostgresSessionRepository(session_factory)
        artifacts = PostgresArtifactStore(
            writer=LocalArtifactWriter(
                artifact_root=tmp_path / "artifacts",
                clock=clock,
                id_factory=id_factory,
            ),
            session_factory=session_factory,
        )
        compactor = SessionContextCompactor(
            artifacts=artifacts,
            summarizer=DeterministicContextSummarizer(),
            clock=clock,
            id_factory=id_factory,
            config=ContextCompactionConfig(
                    max_estimated_tokens=3_000,
                trigger_ratio=0.2,
                keep_recent_evidence=2,
            ),
        )
        provider = ScriptedModelProvider(
            (
                ModelResponse(
                    content=json.dumps(
                        {
                            "type": "RESPOND",
                            "schema_version": "codeturn-v1",
                            "content": "Compacted context retained.",
                        }
                    ),
                    input_tokens=2,
                    output_tokens=2,
                ),
            )
        )
        provider.capabilities = ProviderCapabilities(
            context_window_tokens=5_000,
            max_output_tokens=1_000,
            safety_margin_tokens=400,
        )
        service = SessionService(
            repository=repository,
            provider=provider,
            clock=clock,
            id_factory=id_factory,
            checkpoint_store=PostgresCheckpointStore(session_factory),
            artifact_store=artifacts,
            context_compactor=compactor,
            run_scheduled_turns=True,
        )
        session = await service.create_session(
            mode="CHAT",
            title="Compaction",
            idempotency_key="create-compaction-session-0001",
        )
        await service.send_message(
            session.id,
            content=("Retain this goal and inspect the failing parser. " * 120),
            expected_session_version=session.version,
            idempotency_key="send-compaction-message-0001",
        )
        await service.wait_for_idle()

        stored = await service.get_session(session.id)
        events = await service.list_events(session.id)
        types = [event.type.value for event in events]
        assert types.index("CONTEXT_COMPACTION_STARTED") < types.index("CONTEXT_COMPACTED")
        assert types.index("CONTEXT_COMPACTED") < max(
            index
            for index, event_type in enumerate(types)
            if event_type == "CHECKPOINT_SAVED"
        )
        assert stored.session_context_artifact_id is not None
        summary = next(
            artifact
            for artifact in await service.list_artifacts(session.id)
            if artifact.artifact_id == stored.session_context_artifact_id
        )
        content = json.loads((await artifacts.get(summary)).decode("utf-8"))
        assert content["schema_version"] == "continuity-summary-v3"
        assert content["session_goal"]["text"]
        assert content["current_objective"]["text"]
        assert content["workspace_generation"] == 0
        assert len(content["manifest_hash"]) == 64
        assert content["source_event_range"][0] >= 1
        assert content["source_event_range"][1] <= events[types.index("CONTEXT_COMPACTED")].sequence

    asyncio.run(scenario())
