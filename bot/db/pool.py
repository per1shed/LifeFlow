import asyncio
import logging

import asyncpg

logger = logging.getLogger(__name__)

_pool: asyncpg.Pool | None = None


async def init_pool(
    database_url: str,
    *,
    retries: int = 10,
    delay: float = 2.0,
) -> asyncpg.Pool:
    global _pool
    last_error: Exception | None = None

    for attempt in range(1, retries + 1):
        try:
            _pool = await asyncpg.create_pool(database_url, min_size=1, max_size=10)
            logger.info("🗄️ PostgreSQL — подключено (попытка %s)", attempt)
            return _pool
        except (OSError, asyncpg.PostgresError, ConnectionError) as exc:
            last_error = exc
            logger.warning(
                "⏳ PostgreSQL недоступна (%s/%s): %s",
                attempt,
                retries,
                exc,
            )
            if attempt < retries:
                await asyncio.sleep(delay)

    assert last_error is not None
    raise last_error


async def get_pool() -> asyncpg.Pool:
    if _pool is None:
        raise RuntimeError("Database pool is not initialized")
    return _pool


async def close_pool() -> None:
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None
        logger.info("🗄️ PostgreSQL — соединение закрыто")
