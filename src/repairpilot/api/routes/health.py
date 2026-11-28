from fastapi import APIRouter, Request

from repairpilot.api.errors import ApiError

router = APIRouter()


@router.get("/health/live")
def live() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/health/ready")
async def ready(request: Request) -> dict[str, str]:
    probe = request.app.state.readiness_probe
    try:
        is_ready = probe is not None and await probe()
    except Exception:
        is_ready = False
    if not is_ready:
        raise ApiError(
            "SERVICE_NOT_READY",
            "service dependencies are not ready",
            status_code=503,
        )
    return {"status": "ready"}
