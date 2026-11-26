import json
import logging

from repairpilot.observability.logging import JsonFormatter, redact_headers


def test_authorization_header_is_redacted() -> None:
    assert redact_headers({"Authorization": "Bearer secret"}) == {
        "Authorization": "[REDACTED]"
    }


def test_sensitive_header_matching_is_case_insensitive() -> None:
    headers = {
        "cookie": "session=secret",
        "X-API-Key": "api-secret",
        "Accept": "application/json",
    }

    assert redact_headers(headers) == {
        "cookie": "[REDACTED]",
        "X-API-Key": "[REDACTED]",
        "Accept": "application/json",
    }


def test_json_formatter_emits_structured_log_record() -> None:
    record = logging.LogRecord(
        name="repairpilot.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="request completed",
        args=(),
        exc_info=None,
    )

    payload = json.loads(JsonFormatter().format(record))

    assert payload == {
        "level": "INFO",
        "logger": "repairpilot.test",
        "message": "request completed",
    }
