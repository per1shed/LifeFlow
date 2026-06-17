from datetime import date, datetime, time, timedelta, timezone

import asyncpg

from bot.db.models import FallAsleepEase, SleepGoal, SleepLog, SleepMLProfile, User, UserReminderSettings, WakeType

_SLEEP_COLUMNS = (
    "id, user_id, bed, wake, score, fall_asleep, wake_type, is_open, created_at"
)


class Repository:
    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    @staticmethod
    def _user_from_row(row: asyncpg.Record) -> User:
        return User(
            id=row["id"],
            telegram_id=row["telegram_id"],
            utc_offset_hours=row["utc_offset_hours"],
            welcome_seen=row["welcome_seen"],
            created_at=row["created_at"],
        )

    @staticmethod
    def _sleep_from_row(row: asyncpg.Record) -> SleepLog:
        return SleepLog(
            id=row["id"],
            user_id=row["user_id"],
            bed=row["bed"],
            wake=row["wake"],
            score=row["score"],
            fall_asleep=row["fall_asleep"],
            wake_type=row["wake_type"],
            is_open=row["is_open"],
            created_at=row["created_at"],
        )

    @staticmethod
    def _goal_from_row(row: asyncpg.Record) -> SleepGoal:
        return SleepGoal(
            user_id=row["user_id"],
            target_bed_hour=row["target_bed_hour"],
            target_bed_minute=row["target_bed_minute"],
            target_wake_hour=row["target_wake_hour"],
            target_wake_minute=row["target_wake_minute"],
            reminders_enabled=row["reminders_enabled"],
            updated_at=row["updated_at"],
        )

    async def get_or_create_user(self, telegram_id: int) -> User:
        row = await self._pool.fetchrow(
            """
            INSERT INTO users (telegram_id)
            VALUES ($1)
            ON CONFLICT (telegram_id) DO UPDATE SET telegram_id = EXCLUDED.telegram_id
            RETURNING id, telegram_id, utc_offset_hours, welcome_seen, created_at
            """,
            telegram_id,
        )
        assert row is not None
        return self._user_from_row(row)

    async def get_user_by_id(self, user_id: int) -> User | None:
        row = await self._pool.fetchrow(
            """
            SELECT id, telegram_id, utc_offset_hours, welcome_seen, created_at
            FROM users
            WHERE id = $1
            """,
            user_id,
        )
        if row is None:
            return None
        return self._user_from_row(row)

    async def mark_welcome_seen(self, user_id: int) -> User:
        row = await self._pool.fetchrow(
            """
            UPDATE users SET welcome_seen = TRUE
            WHERE id = $1
            RETURNING id, telegram_id, utc_offset_hours, welcome_seen, created_at
            """,
            user_id,
        )
        assert row is not None
        return self._user_from_row(row)

    async def set_user_timezone(self, user_id: int, utc_offset_hours: int) -> User:
        row = await self._pool.fetchrow(
            """
            UPDATE users SET utc_offset_hours = $2
            WHERE id = $1
            RETURNING id, telegram_id, utc_offset_hours, welcome_seen, created_at
            """,
            user_id,
            utc_offset_hours,
        )
        assert row is not None
        return self._user_from_row(row)

    async def get_sleep_goal(self, user_id: int) -> SleepGoal | None:
        row = await self._pool.fetchrow(
            """
            SELECT user_id, target_bed_hour, target_bed_minute,
                   target_wake_hour, target_wake_minute, reminders_enabled, updated_at
            FROM sleep_goals
            WHERE user_id = $1
            """,
            user_id,
        )
        if row is None:
            return None
        return self._goal_from_row(row)

    async def upsert_sleep_goal(
        self,
        user_id: int,
        *,
        target_bed_hour: int,
        target_bed_minute: int = 0,
        target_wake_hour: int,
        target_wake_minute: int = 0,
        reminders_enabled: bool = True,
    ) -> SleepGoal:
        row = await self._pool.fetchrow(
            """
            INSERT INTO sleep_goals (
                user_id, target_bed_hour, target_bed_minute,
                target_wake_hour, target_wake_minute, reminders_enabled, updated_at
            )
            VALUES ($1, $2, $3, $4, $5, $6, NOW())
            ON CONFLICT (user_id) DO UPDATE SET
                target_bed_hour = EXCLUDED.target_bed_hour,
                target_bed_minute = EXCLUDED.target_bed_minute,
                target_wake_hour = EXCLUDED.target_wake_hour,
                target_wake_minute = EXCLUDED.target_wake_minute,
                reminders_enabled = EXCLUDED.reminders_enabled,
                updated_at = NOW()
            RETURNING user_id, target_bed_hour, target_bed_minute,
                      target_wake_hour, target_wake_minute, reminders_enabled, updated_at
            """,
            user_id,
            target_bed_hour,
            target_bed_minute,
            target_wake_hour,
            target_wake_minute,
            reminders_enabled,
        )
        assert row is not None
        return self._goal_from_row(row)

    async def get_open_sleep(self, user_id: int) -> SleepLog | None:
        row = await self._pool.fetchrow(
            f"""
            SELECT {_SLEEP_COLUMNS}
            FROM sleep_logs
            WHERE user_id = $1 AND is_open = TRUE
            ORDER BY bed DESC
            LIMIT 1
            """,
            user_id,
        )
        if row is None:
            return None
        return self._sleep_from_row(row)

    async def start_sleep(self, user_id: int, bed: datetime) -> SleepLog:
        row = await self._pool.fetchrow(
            f"""
            INSERT INTO sleep_logs (user_id, bed, is_open)
            VALUES ($1, $2, TRUE)
            RETURNING {_SLEEP_COLUMNS}
            """,
            user_id,
            bed,
        )
        assert row is not None
        return self._sleep_from_row(row)

    async def complete_sleep(
        self,
        sleep_id: int,
        *,
        wake: datetime,
        score: int,
        fall_asleep: FallAsleepEase,
        wake_type: WakeType,
    ) -> SleepLog:
        row = await self._pool.fetchrow(
            f"""
            UPDATE sleep_logs
            SET wake = $2, score = $3, fall_asleep = $4, wake_type = $5, is_open = FALSE
            WHERE id = $1
            RETURNING {_SLEEP_COLUMNS}
            """,
            sleep_id,
            wake,
            score,
            fall_asleep,
            wake_type,
        )
        assert row is not None
        return self._sleep_from_row(row)

    async def complete_sleep_with_bed(
        self,
        user_id: int,
        *,
        bed: datetime,
        wake: datetime,
        score: int,
        fall_asleep: FallAsleepEase,
        wake_type: WakeType,
    ) -> SleepLog:
        row = await self._pool.fetchrow(
            f"""
            INSERT INTO sleep_logs (
                user_id, bed, wake, score, fall_asleep, wake_type, is_open
            )
            VALUES ($1, $2, $3, $4, $5, $6, FALSE)
            RETURNING {_SLEEP_COLUMNS}
            """,
            user_id,
            bed,
            wake,
            score,
            fall_asleep,
            wake_type,
        )
        assert row is not None
        return self._sleep_from_row(row)

    async def cancel_open_sleep(self, user_id: int) -> None:
        await self._pool.execute(
            "DELETE FROM sleep_logs WHERE user_id = $1 AND is_open = TRUE",
            user_id,
        )

    async def get_completed_sleeps_between(
        self,
        user_id: int,
        since: datetime,
        until: datetime,
    ) -> list[SleepLog]:
        rows = await self._pool.fetch(
            f"""
            SELECT {_SLEEP_COLUMNS}
            FROM sleep_logs
            WHERE user_id = $1
              AND is_open = FALSE
              AND wake IS NOT NULL
              AND wake >= $2
              AND wake < $3
            ORDER BY wake ASC
            """,
            user_id,
            since,
            until,
        )
        return [self._sleep_from_row(row) for row in rows]

    async def get_completed_sleeps_overlapping_interval(
        self,
        user_id: int,
        since: datetime,
        until: datetime,
    ) -> list[SleepLog]:
        rows = await self._pool.fetch(
            f"""
            SELECT {_SLEEP_COLUMNS}
            FROM sleep_logs
            WHERE user_id = $1
              AND is_open = FALSE
              AND wake IS NOT NULL
              AND bed < $3
              AND wake > $2
            ORDER BY bed ASC
            """,
            user_id,
            since,
            until,
        )
        return [self._sleep_from_row(row) for row in rows]

    async def get_sleeps_overlapping_day(
        self,
        user_id: int,
        local_date: date,
        utc_offset_hours: int,
    ) -> list[SleepLog]:
        tz = timezone(timedelta(hours=utc_offset_hours))
        day_start = datetime.combine(local_date, time.min, tzinfo=tz).astimezone(timezone.utc)
        day_end = day_start + timedelta(days=1)
        rows = await self._pool.fetch(
            f"""
            SELECT {_SLEEP_COLUMNS}
            FROM sleep_logs
            WHERE user_id = $1
              AND bed < $2
              AND (wake IS NULL OR wake > $3)
            ORDER BY bed ASC
            """,
            user_id,
            day_end,
            day_start,
        )
        return [self._sleep_from_row(row) for row in rows]

    async def get_all_completed_sleeps(self, user_id: int, *, limit: int = 180) -> list[SleepLog]:
        rows = await self._pool.fetch(
            f"""
            SELECT {_SLEEP_COLUMNS}
            FROM sleep_logs
            WHERE user_id = $1
              AND is_open = FALSE
              AND wake IS NOT NULL
            ORDER BY wake ASC
            LIMIT $2
            """,
            user_id,
            limit,
        )
        return [self._sleep_from_row(row) for row in rows]

    async def count_completed_sleeps(self, user_id: int) -> int:
        value = await self._pool.fetchval(
            """
            SELECT COUNT(*)
            FROM sleep_logs
            WHERE user_id = $1 AND is_open = FALSE AND wake IS NOT NULL
            """,
            user_id,
        )
        return int(value or 0)

    async def get_sleep_ml_profile(self, user_id: int) -> SleepMLProfile | None:
        row = await self._pool.fetchrow(
            """
            SELECT user_id, session_count, bed_mae, wake_mae, updated_at
            FROM sleep_ml_profiles
            WHERE user_id = $1
            """,
            user_id,
        )
        if row is None:
            return None
        return SleepMLProfile(
            user_id=row["user_id"],
            session_count=row["session_count"],
            bed_mae=row["bed_mae"],
            wake_mae=row["wake_mae"],
            updated_at=row["updated_at"],
        )

    async def upsert_sleep_ml_profile(
        self,
        *,
        user_id: int,
        session_count: int,
        bed_mae: float | None,
        wake_mae: float | None,
    ) -> SleepMLProfile:
        row = await self._pool.fetchrow(
            """
            INSERT INTO sleep_ml_profiles (user_id, session_count, bed_mae, wake_mae, updated_at)
            VALUES ($1, $2, $3, $4, NOW())
            ON CONFLICT (user_id) DO UPDATE SET
                session_count = EXCLUDED.session_count,
                bed_mae = EXCLUDED.bed_mae,
                wake_mae = EXCLUDED.wake_mae,
                updated_at = NOW()
            RETURNING user_id, session_count, bed_mae, wake_mae, updated_at
            """,
            user_id,
            session_count,
            bed_mae,
            wake_mae,
        )
        assert row is not None
        return SleepMLProfile(
            user_id=row["user_id"],
            session_count=row["session_count"],
            bed_mae=row["bed_mae"],
            wake_mae=row["wake_mae"],
            updated_at=row["updated_at"],
        )

    async def list_reminder_users(self) -> list[UserReminderSettings]:
        rows = await self._pool.fetch(
            """
            SELECT u.id AS user_id, u.telegram_id, u.utc_offset_hours, u.created_at AS user_created_at,
                   g.target_bed_hour, g.target_bed_minute,
                   g.target_wake_hour, g.target_wake_minute
            FROM users u
            JOIN sleep_goals g ON g.user_id = u.id
            WHERE u.utc_offset_hours IS NOT NULL
              AND g.reminders_enabled = TRUE
            """
        )
        return [
            UserReminderSettings(
                user_id=row["user_id"],
                telegram_id=row["telegram_id"],
                utc_offset_hours=row["utc_offset_hours"],
                user_created_at=row["user_created_at"],
                target_bed_hour=row["target_bed_hour"],
                target_bed_minute=row["target_bed_minute"],
                target_wake_hour=row["target_wake_hour"],
                target_wake_minute=row["target_wake_minute"],
            )
            for row in rows
        ]
