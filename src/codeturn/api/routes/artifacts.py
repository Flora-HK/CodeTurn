from typing import cast
from uuid import UUID

from fastapi import APIRouter, Request, Response

from codeturn.api.projections import artifact_response
from codeturn.api.schemas import ArtifactResponse
from codeturn.application.session_service import SessionService

router = APIRouter(prefix="/sessions")


@router.get("/{session_id}/artifacts", response_model=list[ArtifactResponse])
async def list_artifacts(session_id: UUID, request: Request):
    artifacts = await _service(request).list_artifacts(session_id)
    return [artifact_response(artifact) for artifact in artifacts]


@router.get("/{session_id}/artifacts/{artifact_id}")
async def download_artifact(
    session_id: UUID,
    artifact_id: UUID,
    request: Request,
) -> Response:
    reference, content = await _service(request).read_artifact(session_id, artifact_id)
    return Response(
        content=content,
        media_type=reference.media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{reference.artifact_id}.bin"',
            "Content-Length": str(len(content)),
        },
    )


def _service(request: Request) -> SessionService:
    return cast(SessionService, request.app.state.session_service)
