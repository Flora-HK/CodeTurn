from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from codeturn.api.auth import require_operator_token
from codeturn.api.schemas import PickRepositoryResponse
from codeturn.ports.repository_picker import RepositoryPickerUnavailable

router = APIRouter(
    prefix="/workspaces",
    dependencies=[Depends(require_operator_token)],
)


@router.post("/pick-repository", response_model=PickRepositoryResponse)
async def pick_repository(request: Request):
    settings = request.app.state.settings
    if settings.host not in {"127.0.0.1", "::1", "localhost"}:
        return JSONResponse(
            status_code=403,
            content={
                "error": {
                    "code": "PICKER_LOCAL_ONLY",
                    "message": "repository picker is local-only",
                }
            },
        )
    allowed_root = settings.allowed_workspace_root
    if allowed_root is None:
        return JSONResponse(
            status_code=400,
            content={
                "error": {
                    "code": "WORKSPACE_ROOT_REQUIRED",
                    "message": "allowed workspace root is required",
                }
            },
        )
    lock = request.app.state.repository_picker_lock
    picker = request.app.state.repository_picker
    if picker is None:
        return JSONResponse(
            status_code=503,
            content={
                "error": {
                    "code": "PICKER_UNAVAILABLE",
                    "message": "repository picker is unavailable",
                }
            },
        )
    if lock.locked():
        return JSONResponse(
            status_code=409,
            content={
                "error": {
                    "code": "PICKER_BUSY",
                    "message": "repository picker is already open",
                }
            },
        )
    async with lock:
        try:
            relative = await picker.pick(allowed_root)
        except RepositoryPickerUnavailable as exc:
            return JSONResponse(
                status_code=503,
                content={
                    "error": {
                        "code": "PICKER_UNAVAILABLE",
                        "message": str(exc),
                    }
                },
            )
        except ValueError as exc:
            return JSONResponse(
                status_code=400,
                content={
                    "error": {
                        "code": "INVALID_REPOSITORY",
                        "message": str(exc),
                    }
                },
            )
        if relative is None:
            response = PickRepositoryResponse(
                repository_path=None,
                cancelled=True,
            )
            return JSONResponse(
                status_code=200,
                content=response.model_dump(mode="json"),
            )
        response = PickRepositoryResponse(
            repository_path=relative,
            cancelled=False,
        )
        return JSONResponse(
            status_code=200,
            content=response.model_dump(mode="json"),
        )
