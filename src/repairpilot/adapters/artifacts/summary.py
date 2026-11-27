from uuid import UUID

from repairpilot.adapters.artifacts.local import LocalArtifactWriter
from repairpilot.domain.enums import ArtifactKind
from repairpilot.domain.run import AgentRun
from repairpilot.runtime.context_models import SummaryWriter


def build_summary_writer(artifacts: LocalArtifactWriter) -> SummaryWriter:
    async def write_summary(run: AgentRun, summary: str) -> UUID:
        stored = artifacts.write(
            run.workspace_ref.workspace_id,
            run.id,
            ArtifactKind.SUMMARY,
            "application/json",
            summary.encode("utf-8"),
        )
        return stored.ref.artifact_id

    return write_summary
