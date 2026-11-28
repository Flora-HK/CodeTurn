from datetime import UTC, datetime
from typing import cast
from uuid import UUID

from repairpilot.application.runs import RunService
from repairpilot.domain.artifacts import ArtifactRef
from repairpilot.domain.enums import ArtifactKind
from tests.contract.api.conftest import client_for
from tests.contract.api.test_runs_api import FakeRunService, completed_run

NOW = datetime(2026, 11, 28, 12, tzinfo=UTC)
ARTIFACT_ID = UUID(int=11_101)


class ArtifactService(FakeRunService):
    async def list_artifacts(self, run_id: UUID):
        _ = run_id
        return (artifact(),)

    async def read_artifact(self, run_id: UUID, artifact_id: UUID):
        assert artifact_id == ARTIFACT_ID
        return artifact(), b"patch\n"

    async def get(self, run_id: UUID):
        _ = run_id
        return completed_run()


def artifact() -> ArtifactRef:
    return ArtifactRef(
        artifact_id=ARTIFACT_ID,
        run_id=completed_run().id,
        kind=ArtifactKind.PATCH,
        media_type="text/x-diff",
        size_bytes=6,
        sha256="a" * 64,
        storage_ref=f"{ARTIFACT_ID}.bin",
        created_at=NOW,
    )


def test_artifact_list_and_download_hide_storage_reference() -> None:
    with client_for(run_service=cast(RunService, ArtifactService())) as client:
        listing = client.get(f"/api/v1/agent/runs/{completed_run().id}/artifacts")
        download = client.get(f"/api/v1/agent/runs/{completed_run().id}/artifacts/{ARTIFACT_ID}")

    assert listing.status_code == 200
    assert listing.json()[0]["artifact_id"] == str(ARTIFACT_ID)
    assert "storage_ref" not in listing.json()[0]
    assert download.status_code == 200
    assert download.content == b"patch\n"
    assert download.headers["content-type"].startswith("text/x-diff")
