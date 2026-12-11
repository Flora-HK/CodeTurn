from typing import Annotated, cast
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse

from codeturn.api.auth import require_operator_token
from codeturn.api.schemas import AdmitMemoryRequest, MemoryResponse
from codeturn.application.memory_policy import MemoryAdmissionDenied
from codeturn.application.memory_service import MemoryService

OPERATOR_NAMESPACE = "user/local-operator"

router = APIRouter(
    prefix="/memories",
    dependencies=[Depends(require_operator_token)],
)


@router.post("", status_code=201, response_model=MemoryResponse)
async def admit_memory(
    body: AdmitMemoryRequest,
    request: Request,
) -> JSONResponse:
    if body.namespace != OPERATOR_NAMESPACE:
        raise MemoryAdmissionDenied(
            "operator token is not authorized for this memory namespace"
        )
    record = await _service(request).admit(
        namespace=OPERATOR_NAMESPACE,
        kind=body.kind,
        content=body.content,
        source_kind=body.source_kind,
        source_event_ids=body.source_event_ids,
    )
    return JSONResponse(
        status_code=201,
        content=MemoryResponse.from_record(record).model_dump(mode="json"),
    )


@router.get("/search", response_model=list[MemoryResponse])
async def search_memories(
    request: Request,
    query: Annotated[str, Query(min_length=1, max_length=2_000)],
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
) -> list[MemoryResponse]:
    hits = await _service(request).search(
        query,
        namespace=OPERATOR_NAMESPACE,
        limit=limit,
    )
    return [MemoryResponse.from_record(hit.record) for hit in hits]


@router.post("/{memory_id}/revoke", response_model=MemoryResponse)
async def revoke_memory(
    memory_id: UUID,
    request: Request,
) -> MemoryResponse:
    record = await _service(request).revoke(
        memory_id,
        expected_namespace=OPERATOR_NAMESPACE,
    )
    return MemoryResponse.from_record(record)


def _service(request: Request) -> MemoryService:
    return cast(MemoryService, request.app.state.memory_service)
