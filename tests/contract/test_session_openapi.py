from codeturn.api.app import create_app
from codeturn.config.settings import Settings


def test_session_openapi_exposes_required_routes() -> None:
    app = create_app(Settings(_env_file=None))
    paths = app.openapi()["paths"]
    assert {
        "/api/v1/sessions",
        "/api/v1/sessions/start",
        "/api/v1/sessions/{session_id}/messages",
        "/api/v1/sessions/{session_id}/archive",
        "/api/v1/sessions/{session_id}/unarchive",
        "/api/v1/sessions/{session_id}/events/stream",
        "/api/v1/sessions/{session_id}/turns/{turn_id}/cancel",
        "/api/v1/sessions/{session_id}/turns/{turn_id}/plan",
        "/api/v1/sessions/{session_id}/approvals/{approval_id}",
        "/api/v1/sessions/{session_id}/artifacts",
        "/api/v1/observability/metrics",
        "/api/v1/observability/traces/{trace_id}",
        "/api/v1/workspaces/pick-repository",
    } <= set(paths)
    assert "patch" in paths["/api/v1/sessions/{session_id}"]
