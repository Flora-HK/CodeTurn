import os

DATABASE_URL = os.environ.get(
    "REPAIRPILOT_DATABASE_URL",
    "postgresql+asyncpg://repairpilot:repairpilot@127.0.0.1:5433/repairpilot_test",
)
