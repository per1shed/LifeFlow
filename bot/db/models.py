from dataclasses import dataclass
from datetime import datetime
from typing import Literal

FallAsleepEase = Literal["easy", "hard", "neutral"]
WakeType = Literal["natural", "alarm"]


@dataclass(frozen=True, slots=True)
class User:
    id: int
    telegram_id: int
    utc_offset_hours: int | None
    welcome_seen: bool
    created_at: datetime


@dataclass(frozen=True, slots=True)
class SleepLog:
    id: int
    user_id: int
    bed: datetime
    wake: datetime | None
    score: int | None
    fall_asleep: FallAsleepEase | None
    wake_type: WakeType | None
    is_open: bool
    created_at: datetime


@dataclass(frozen=True, slots=True)
class SleepGoal:
    user_id: int
    target_bed_hour: int
    target_bed_minute: int
    target_wake_hour: int
    target_wake_minute: int
    reminders_enabled: bool
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class SleepMLProfile:
    user_id: int
    session_count: int
    bed_mae: float | None
    wake_mae: float | None
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class UserReminderSettings:
    user_id: int
    telegram_id: int
    utc_offset_hours: int
    user_created_at: datetime
    target_bed_hour: int
    target_bed_minute: int
    target_wake_hour: int
    target_wake_minute: int
