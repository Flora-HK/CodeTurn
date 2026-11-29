from fastapi import Header, Request

from codeturn.domain.errors import DomainError, ErrorCode


class Unauthorized(DomainError):
    code = ErrorCode.UNAUTHORIZED


async def require_operator_token(
    request: Request,
    authorization: str | None = Header(default=None),
) -> None:
    token = request.app.state.settings.api_token
    if token is None:
        return
    expected = f"Bearer {token.get_secret_value()}"
    if authorization != expected:
        raise Unauthorized("operator token is invalid")
