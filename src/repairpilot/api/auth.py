import hmac

from fastapi import Request

from repairpilot.api.errors import ApiError


async def require_operator_token(request: Request) -> None:
    token = request.app.state.settings.api_token
    if token is None:
        return
    authorization = request.headers.get("Authorization")
    if authorization is None:
        raise ApiError("AUTH_REQUIRED", "authorization token is required", status_code=401)
    scheme, separator, value = authorization.partition(" ")
    if (
        not separator
        or scheme.lower() != "bearer"
        or not hmac.compare_digest(value, token.get_secret_value())
    ):
        raise ApiError("INVALID_TOKEN", "authorization token is invalid", status_code=401)
