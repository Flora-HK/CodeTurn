from collections.abc import Generator
from contextlib import contextmanager
from contextvars import ContextVar
from uuid import UUID

TRACE_ID_HEADER = "X-Trace-ID"

_current_trace_id: ContextVar[UUID | None] = ContextVar(
    "codeturn_trace_id",
    default=None,
)


def current_trace_id() -> UUID | None:
    return _current_trace_id.get()


@contextmanager
def trace_scope(trace_id: UUID) -> Generator[None]:
    token = _current_trace_id.set(trace_id)
    try:
        yield
    finally:
        _current_trace_id.reset(token)
