import time
from uuid import UUID, uuid4

from fastapi.responses import JSONResponse
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from codeturn.domain.tracing import TRACE_ID_HEADER, trace_scope
from codeturn.observability import HttpMetrics


class TraceContextMiddleware:
    def __init__(self, app: ASGIApp, *, metrics: HttpMetrics) -> None:
        self.app = app
        self.metrics = metrics

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        started = time.perf_counter()
        headers = Headers(scope=scope)
        raw_trace_id = headers.get(TRACE_ID_HEADER)
        trace_id = self._parse_trace_id(raw_trace_id)
        if raw_trace_id is not None and trace_id is None:
            generated = uuid4()
            response = JSONResponse(
                status_code=400,
                content={
                    "error": {
                        "code": "TRACE_ID_INVALID",
                        "message": "X-Trace-ID must be a UUID",
                    }
                },
                headers={TRACE_ID_HEADER: str(generated)},
            )
            await response(scope, receive, send)
            self.metrics.record_request(
                status_code=400,
                duration_ms=(time.perf_counter() - started) * 1_000,
            )
            return

        selected_trace_id = trace_id or uuid4()
        status_code = 500

        async def send_with_trace(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message["status"])
                mutable_headers = MutableHeaders(scope=message)
                mutable_headers[TRACE_ID_HEADER] = str(selected_trace_id)
            await send(message)

        with trace_scope(selected_trace_id):
            try:
                await self.app(scope, receive, send_with_trace)
            finally:
                self.metrics.record_request(
                    status_code=status_code,
                    duration_ms=(time.perf_counter() - started) * 1_000,
                )

    @staticmethod
    def _parse_trace_id(value: str | None) -> UUID | None:
        if value is None:
            return None
        try:
            return UUID(value)
        except (ValueError, TypeError):
            return None
