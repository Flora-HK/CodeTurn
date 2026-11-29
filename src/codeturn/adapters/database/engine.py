from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from codeturn.config.settings import Settings


def create_database_engine(settings: Settings) -> AsyncEngine:
    if settings.database_url is None:
        raise ValueError("CODETURN_DATABASE_URL is required")
    url = settings.database_url.get_secret_value()
    if not url.startswith("postgresql+asyncpg://"):
        raise ValueError("CODETURN_DATABASE_URL must use postgresql+asyncpg")
    return create_async_engine(url, pool_pre_ping=True)


def create_session_factory(
    engine: AsyncEngine,
) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)
