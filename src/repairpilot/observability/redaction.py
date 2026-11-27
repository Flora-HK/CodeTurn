import re

_SECRET_ASSIGNMENT = re.compile(
    r"(?i)\b(api[_-]?key|authorization|token|password|secret)\b"
    r"\s*[:=]\s*(?:bearer\s+)?[^\s,;]+"
)
_BEARER = re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]+")
_WINDOWS_PATH = re.compile(r"(?i)\b[A-Z]:\\[^\s\"']+")
_POSIX_PATH = re.compile(r"(?<![\w/])/(?:home|Users|tmp|var|private)/[^\s\"']+")


def redact_sensitive_text(value: str) -> str:
    redacted = _SECRET_ASSIGNMENT.sub(
        lambda match: f"{match.group(1)}=[redacted]",
        value,
    )
    redacted = _BEARER.sub("Bearer [redacted]", redacted)
    return redacted


def redact_local_paths(value: str) -> str:
    return _POSIX_PATH.sub("[local-path]", _WINDOWS_PATH.sub("[local-path]", value))


def redact_context_text(value: str) -> str:
    return redact_local_paths(redact_sensitive_text(value))
