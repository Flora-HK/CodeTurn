import pytest

from codeturn.config.database_profiles import database_url, profile_database_urls


def test_database_profiles_resolve_to_distinct_databases() -> None:
    urls = profile_database_urls(environ={})

    assert urls["dev"].endswith("/repairpilot_dev")
    assert urls["test"].endswith("/repairpilot_test")
    assert urls["e2e"].endswith("/repairpilot_e2e")
    assert urls["eval"].endswith("/repairpilot_eval")
    assert len(set(urls.values())) == 4


def test_test_profile_ignores_application_database_override() -> None:
    url = database_url(
        "test",
        environ={
            "CODETURN_DATABASE_URL": (
                "postgresql+asyncpg://repairpilot:repairpilot@127.0.0.1:5433/"
                "repairpilot_dev"
            )
        },
    )

    assert url.endswith("/repairpilot_test")


def test_test_profile_rejects_development_database_override() -> None:
    with pytest.raises(ValueError, match="repairpilot_test"):
        database_url(
            "test",
            environ={
                "CODETURN_TEST_DATABASE_URL": (
                    "postgresql+asyncpg://repairpilot:repairpilot@127.0.0.1:5433/"
                    "repairpilot_dev"
                )
            },
        )
