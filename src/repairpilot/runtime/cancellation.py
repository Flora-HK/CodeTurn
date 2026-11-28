class CancellationSignal:
    def __init__(self) -> None:
        self._reason: str | None = None

    def request(self, reason: str = "user_requested") -> None:
        normalized = reason.strip()
        if not normalized or len(normalized) > 8_000:
            raise ValueError("cancellation reason must be between 1 and 8000 characters")
        if self._reason is None:
            self._reason = normalized

    @property
    def requested(self) -> bool:
        return self._reason is not None

    @property
    def reason(self) -> str | None:
        return self._reason
