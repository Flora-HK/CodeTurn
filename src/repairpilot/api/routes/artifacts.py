from typing import cast
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response

from repairpilot.api.auth import require_operator_token
from repairpilot.api.errors import ApiError
from repairpilot.api.projections import artifact_response
from repairpilot.api.schemas import ArtifactResponse
from repairpilot.application.runs import RunService

router = APIRouter(
    prefix="/agent/runs",
    dependencies=[Depends(require_operator_token)],
)


@router.get("/{run_id}/artifacts", response_model=list[ArtifactResponse])
async def list_artifacts(run_id: UUID, request: Request):
    artifacts = await _service(request).list_artifacts(run_id)
    return [artifact_response(artifact) for artifact in artifacts]


@router.get("/{run_id}/artifacts/{artifact_id}")
async def download_artifact(
    run_id: UUID,
    artifact_id: UUID,
    request: Request,
) -> Response:
    reference, content = await _service(request).read_artifact(run_id, artifact_id)
    return Response(
        content=content,
        media_type=reference.media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{reference.artifact_id}.bin"',
            "Content-Length": str(len(content)),
        },
    )


def _service(request: Request) -> RunService:
    service = request.app.state.run_service
    if service is None:
        raise ApiError(
            "SERVICE_NOT_READY",
            "run service is not configured",
            status_code=503,
        )
    return cast(RunService, service)
