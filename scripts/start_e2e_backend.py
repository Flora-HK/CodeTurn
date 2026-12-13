import argparse
import os
import subprocess
import sys
from pathlib import Path

import uvicorn

DEFAULT_E2E_DATABASE_URL = (
    "postgresql+asyncpg://repairpilot:repairpilot@127.0.0.1:5433/repairpilot_e2e"
)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    arguments = parser.parse_args()
    repo_root = Path(__file__).resolve().parents[1]
    database_url = os.environ.get(
        "CODETURN_E2E_DATABASE_URL",
        DEFAULT_E2E_DATABASE_URL,
    )
    if not database_url.endswith("/repairpilot_e2e"):
        raise ValueError("CODETURN_E2E_DATABASE_URL must target repairpilot_e2e")
    environment = os.environ.copy()
    environment["CODETURN_DATABASE_URL"] = database_url
    os.environ.update(environment)
    if sys.platform == "win32":
        subprocess.run(
            (
                "powershell.exe",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(repo_root / "scripts" / "ensure-databases.ps1"),
                "-StartPostgres",
            ),
            cwd=repo_root,
            env=environment,
            check=True,
        )
    subprocess.run(
        (
            sys.executable,
            "-m",
            "alembic",
            "-c",
            "alembic.ini",
            "upgrade",
            "head",
        ),
        cwd=repo_root,
        env=environment,
        check=True,
    )
    uvicorn.run(
        "codeturn.composition:create_api_app",
        factory=True,
        host="127.0.0.1",
        port=arguments.port,
        log_level="info",
    )


if __name__ == "__main__":
    main()
