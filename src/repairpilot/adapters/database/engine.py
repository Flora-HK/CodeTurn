from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from repairpilot.config.settings import Settings
from repairpilot.domain.errors import DomainError, ErrorCode


class DatabaseUnavailable(DomainError):
    code = ErrorCode.DATABASE_UNAVAILABLE


def database_url(settings: Settings) -> str:
    if settings.database_url is None:
        raise DatabaseUnavailable("database is not configured")
    value = settings.database_url.get_secret_value()
    if not value.startswith("postgresql+asyncpg://"):
        raise DatabaseUnavailable("database URL must use asyncpg")
    return value


def create_database_engine(settings: Settings) -> AsyncEngine:
    return create_async_engine(database_url(settings), pool_pre_ping=True)


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)
