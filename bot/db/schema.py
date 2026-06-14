import asyncpg
import logging

logger = logging.getLogger(__name__)

SCHEMA_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS users (
        id          BIGSERIAL PRIMARY KEY,
        telegram_id BIGINT NOT NULL UNIQUE,
        created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS sleep_logs (
        id       BIGSERIAL PRIMARY KEY,
        user_id  BIGINT NOT NULL REFERENCES users (id) ON DELETE CASCADE,
        bed      TIMESTAMPTZ NOT NULL,
        wake     TIMESTAMPTZ,
        score    SMALLINT CHECK (score IS NULL OR score BETWEEN 1 AND 10),
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        is_open BOOLEAN NOT NULL DEFAULT FALSE,
        fall_asleep VARCHAR(16) CHECK (
            fall_asleep IS NULL OR fall_asleep IN ('easy', 'hard', 'neutral')
        ),
        wake_type VARCHAR(16) CHECK (
            wake_type IS NULL OR wake_type IN ('natural', 'alarm')
        )
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_sleep_logs_user_wake
        ON sleep_logs (user_id, wake DESC)
    """,
    """
    ALTER TABLE users
        ADD COLUMN IF NOT EXISTS utc_offset_hours SMALLINT
        CHECK (utc_offset_hours IS NULL OR utc_offset_hours BETWEEN -12 AND 14)
    """,
    """
    ALTER TABLE users
        ADD COLUMN IF NOT EXISTS welcome_seen BOOLEAN NOT NULL DEFAULT FALSE
    """,
    """
    UPDATE users SET welcome_seen = TRUE WHERE utc_offset_hours IS NOT NULL
    """,
    """
    ALTER TABLE sleep_logs
        ADD COLUMN IF NOT EXISTS is_open BOOLEAN NOT NULL DEFAULT FALSE
    """,
    """
    ALTER TABLE sleep_logs
        ADD COLUMN IF NOT EXISTS fall_asleep VARCHAR(16)
    """,
    """
    ALTER TABLE sleep_logs
        ADD COLUMN IF NOT EXISTS wake_type VARCHAR(16)
    """,
    """
    ALTER TABLE sleep_logs ALTER COLUMN wake DROP NOT NULL
    """,
    """
    ALTER TABLE sleep_logs ALTER COLUMN score DROP NOT NULL
    """,
    """
    ALTER TABLE sleep_logs DROP CONSTRAINT IF EXISTS sleep_wake_after_bed
    """,
    """
    DO $$
    BEGIN
        IF NOT EXISTS (
            SELECT 1 FROM pg_constraint WHERE conname = 'sleep_wake_after_bed_check'
        ) THEN
            ALTER TABLE sleep_logs
                ADD CONSTRAINT sleep_wake_after_bed_check
                CHECK (is_open OR (wake IS NOT NULL AND wake > bed));
        END IF;
    END $$
    """,
    """
    CREATE UNIQUE INDEX IF NOT EXISTS idx_sleep_open_per_user
        ON sleep_logs (user_id) WHERE is_open = TRUE
    """,
    """
    CREATE TABLE IF NOT EXISTS sleep_goals (
        user_id BIGINT PRIMARY KEY REFERENCES users (id) ON DELETE CASCADE,
        target_bed_hour SMALLINT NOT NULL CHECK (target_bed_hour BETWEEN 0 AND 23),
        target_bed_minute SMALLINT NOT NULL DEFAULT 0 CHECK (target_bed_minute BETWEEN 0 AND 59),
        target_wake_hour SMALLINT NOT NULL CHECK (target_wake_hour BETWEEN 0 AND 23),
        target_wake_minute SMALLINT NOT NULL DEFAULT 0 CHECK (target_wake_minute BETWEEN 0 AND 59),
        reminders_enabled BOOLEAN NOT NULL DEFAULT TRUE,
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS sleep_ml_profiles (
        user_id BIGINT PRIMARY KEY REFERENCES users (id) ON DELETE CASCADE,
        session_count INTEGER NOT NULL DEFAULT 0,
        bed_mae REAL,
        wake_mae REAL,
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
)


async def init_schema(pool: asyncpg.Pool) -> None:
    async with pool.acquire() as conn:
        async with conn.transaction():
            for statement in SCHEMA_STATEMENTS:
                await conn.execute(statement)
    logger.info("📋 Схема БД — проверена")
