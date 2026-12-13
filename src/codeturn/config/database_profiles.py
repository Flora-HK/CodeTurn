import os
from collections.abc import Mapping
from typing import Literal
from urllib.parse import urlsplit

DatabaseProfile = Literal["dev", "test", "e2e", "eval"]

_ENVIRONMENT_VARIABLES: dict[DatabaseProfile, str] = {
    "dev": "CODETURN_DEV_DATABASE_URL",
    "test": "CODETURN_TEST_DATABASE_URL",
    "e2e": "CODETURN_E2E_DATABASE_URL",
    "eval": "CODETURN_EVAL_DATABASE_URL",
}
_DEFAULT_URLS: dict[DatabaseProfile, str] = {
    profile: (
        "postgresql+asyncpg://repairpilot:repairpilot@127.0.0.1:5433/"
        f"repairpilot_{profile}"
    )
    for profile in _ENVIRONMENT_VARIABLES
}


def database_url(
    profile: DatabaseProfile,
    *,
    environ: Mapping[str, str] | None = None,
) -> str:
    values = os.environ if environ is None else environ
    value = values.get(_ENVIRONMENT_VARIABLES[profile], _DEFAULT_URLS[profile])
    database_name = urlsplit(value).path.lstrip("/")
    expected_name = f"repairpilot_{profile}"
    if database_name != expected_name:
        raise ValueError(
            f"{_ENVIRONMENT_VARIABLES[profile]} must target {expected_name}"
        )
    return value


def profile_database_urls(
    *,
    environ: Mapping[str, str] | None = None,
) -> dict[DatabaseProfile, str]:
    return {
        profile: database_url(profile, environ=environ)
        for profile in _ENVIRONMENT_VARIABLES
    }
