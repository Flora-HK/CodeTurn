_PUBLIC_MESSAGES = {
    "UNAUTHORIZED": "authentication required",
    "VALIDATION_ERROR": "request validation failed",
    "INTERNAL_ERROR": "internal server error",
}


def public_error_body(
    *,
    code: str,
    request_id: str | None = None,
) -> dict[str, object]:
    error: dict[str, object] = {
        "code": code,
        "message": _PUBLIC_MESSAGES.get(code, "request failed"),
    }
    if request_id:
        error["trace_id"] = request_id
    return {"error": error}
