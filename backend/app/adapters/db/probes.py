"""PostgreSQL readiness probe adapter."""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.adapters.db.session import normalize_asyncpg_url
from app.domain.ports import ProbeResult


class PostgresProbe:
    """Checks PostgreSQL connectivity using a lightweight SELECT 1 query."""

    name = "postgres"

    def __init__(self, database_url: str, timeout_seconds: float = 2.0) -> None:
        self._database_url = database_url
        self._timeout_seconds = timeout_seconds

    async def check(self) -> ProbeResult:
        """Attempt a short-lived connection to PostgreSQL."""
        clean_url, connect_args = normalize_asyncpg_url(self._database_url)
        connect_args["timeout"] = self._timeout_seconds
        engine = create_async_engine(
            clean_url,
            pool_pre_ping=True,
            connect_args=connect_args,
        )
        try:
            async with engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
            return ProbeResult(name=self.name, healthy=True, detail="ok")
        except Exception as exc:  # noqa: BLE001
            return ProbeResult(name=self.name, healthy=False, detail=str(exc))
        finally:
            await engine.dispose()
