from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

import numpy as np

from bot.db.models import SleepGoal, SleepLog
from bot.ml.constants import FEATURE_NAMES, MAX_SLEEP_DURATION_HOURS, MIN_SLEEP_DURATION_HOURS
from bot.utils.timezone import to_user_local, user_local_now


def minutes_since_midnight(hour: int, minute: int = 0) -> int:
    return hour * 60 + minute


def local_minutes(dt: datetime, utc_offset_hours: int) -> int:
    local = to_user_local(dt, utc_offset_hours)
    return local.hour * 60 + local.minute


def minutes_to_label(total_minutes: int) -> str:
    total_minutes %= 24 * 60
    return f"{total_minutes // 60:02d}:{total_minutes % 60:02d}"


def round_minutes(value: float, step: int = 5) -> int:
    rounded = int(round(value / step) * step)
    return rounded % (24 * 60)


def circular_diff_minutes(actual: int, target: int) -> int:
    diff = actual - target
    if diff > 12 * 60:
        diff -= 24 * 60
    if diff < -12 * 60:
        diff += 24 * 60
    return diff


def sleep_duration_hours(sleep: SleepLog) -> float:
    if sleep.wake is None:
        return 0.0
    return (sleep.wake - sleep.bed).total_seconds() / 3600


def is_valid_training_sleep(sleep: SleepLog) -> bool:
    if sleep.wake is None:
        return False
    duration = sleep_duration_hours(sleep)
    return MIN_SLEEP_DURATION_HOURS <= duration <= MAX_SLEEP_DURATION_HOURS


def _circular_mean_minutes(values: list[int]) -> tuple[float, float]:
    if not values:
        return 0.0, 1.0
    radians = [math.radians(value / (24 * 60) * 360.0) for value in values]
    sin_mean = sum(math.sin(r) for r in radians) / len(radians)
    cos_mean = sum(math.cos(r) for r in radians) / len(radians)
    return sin_mean, cos_mean


def _circular_std_minutes(values: list[int]) -> float:
    if len(values) < 2:
        return 0.0
    sin_mean, cos_mean = _circular_mean_minutes(values)
    resultant = math.hypot(sin_mean, cos_mean)
    if resultant < 1e-6:
        return 90.0
    std_rad = math.sqrt(max(0.0, -2.0 * math.log(resultant)))
    return round(std_rad / (2.0 * math.pi) * 24 * 60, 1)


def target_sleep_hours(goal: SleepGoal) -> float:
    bed = minutes_since_midnight(goal.target_bed_hour, goal.target_bed_minute)
    wake = minutes_since_midnight(goal.target_wake_hour, goal.target_wake_minute)
    if wake <= bed:
        wake += 24 * 60
    return round((wake - bed) / 60.0, 1)


def sleep_debt_hours(
    sleeps: list[SleepLog],
    goal: SleepGoal,
    utc_offset_hours: int,
    days: int = 7,
    *,
    tracking_start: date | None = None,
) -> float:
    target = target_sleep_hours(goal)
    by_day: dict[date, float] = {}
    for sleep in sleeps:
        if sleep.wake is None:
            continue
        day = to_user_local(sleep.wake, utc_offset_hours).date()
        hours = sleep_duration_hours(sleep)
        by_day[day] = by_day.get(day, 0.0) + hours

    if not by_day:
        return 0.0

    count_from = min(by_day.keys())
    if tracking_start is not None:
        count_from = max(count_from, tracking_start)

    debt = 0.0
    today = user_local_now(utc_offset_hours).date()
    for offset in range(days):
        day = today - timedelta(days=offset)
        if day < count_from:
            continue
        actual = by_day.get(day, 0.0)
        debt += max(0.0, target - actual)
    return round(debt, 1)


@dataclass(frozen=True, slots=True)
class SleepFeatureVector:
    target_bed_min: float
    target_wake_min: float
    sleep_debt_7d: float
    sleep_debt_3d: float
    avg_bed_sin: float
    avg_bed_cos: float
    avg_wake_sin: float
    avg_wake_cos: float
    bed_std_min: float
    wake_std_min: float
    avg_duration_h: float
    last_duration_h: float
    avg_score: float
    last_score: float
    bed_weekday: float
    wake_weekday: float
    is_weekend: float
    hard_sleep_ratio: float
    alarm_wake_ratio: float
    sessions_7d: float

    def to_array(self) -> np.ndarray:
        return np.array([getattr(self, name) for name in FEATURE_NAMES], dtype=np.float64)


def _recent_sleeps_before(
    sleeps: list[SleepLog],
    before: datetime,
    *,
    days: int = 7,
) -> list[SleepLog]:
    since = before - timedelta(days=days)
    return [
        sleep for sleep in sleeps
        if sleep.wake is not None and since <= sleep.wake < before
    ]


def build_features_for_context(
    *,
    goal: SleepGoal,
    history: list[SleepLog],
    utc_offset_hours: int,
    at: datetime | None = None,
    tracking_start: date | None = None,
) -> SleepFeatureVector:
    now = at or datetime.now(timezone.utc)
    local_now = to_user_local(now, utc_offset_hours)
    prior = [sleep for sleep in history if sleep.wake and sleep.wake <= now]
    recent = _recent_sleeps_before(prior, now, days=7)

    bed_values = [local_minutes(sleep.bed, utc_offset_hours) for sleep in recent]
    wake_values = [local_minutes(sleep.wake, utc_offset_hours) for sleep in recent if sleep.wake]
    bed_sin, bed_cos = _circular_mean_minutes(bed_values)
    wake_sin, wake_cos = _circular_mean_minutes(wake_values)

    durations = [sleep_duration_hours(sleep) for sleep in recent]
    scores = [float(sleep.score) for sleep in recent if sleep.score is not None]
    hard_count = sum(1 for sleep in recent if sleep.fall_asleep == "hard")
    alarm_count = sum(1 for sleep in recent if sleep.wake_type == "alarm")

    last = recent[-1] if recent else None
    last_duration = sleep_duration_hours(last) if last else target_sleep_hours(goal)
    last_score = float(last.score) if last and last.score is not None else 7.0

    tomorrow = local_now.date() + timedelta(days=1)
    return SleepFeatureVector(
        target_bed_min=float(minutes_since_midnight(goal.target_bed_hour, goal.target_bed_minute)),
        target_wake_min=float(minutes_since_midnight(goal.target_wake_hour, goal.target_wake_minute)),
        sleep_debt_7d=sleep_debt_hours(prior, goal, utc_offset_hours, tracking_start=tracking_start),
        sleep_debt_3d=sleep_debt_hours(prior, goal, utc_offset_hours, days=3, tracking_start=tracking_start),
        avg_bed_sin=bed_sin,
        avg_bed_cos=bed_cos,
        avg_wake_sin=wake_sin,
        avg_wake_cos=wake_cos,
        bed_std_min=_circular_std_minutes(bed_values),
        wake_std_min=_circular_std_minutes(wake_values),
        avg_duration_h=round(sum(durations) / len(durations), 2) if durations else target_sleep_hours(goal),
        last_duration_h=round(last_duration, 2),
        avg_score=round(sum(scores) / len(scores), 2) if scores else 7.0,
        last_score=round(last_score, 2),
        bed_weekday=float(local_now.weekday()),
        wake_weekday=float(tomorrow.weekday()),
        is_weekend=1.0 if local_now.weekday() >= 5 else 0.0,
        hard_sleep_ratio=round(hard_count / len(recent), 2) if recent else 0.0,
        alarm_wake_ratio=round(alarm_count / len(recent), 2) if recent else 0.0,
        sessions_7d=float(len(recent)),
    )
