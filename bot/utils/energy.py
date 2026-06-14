from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from bot.db.models import Activity, SleepLog
from bot.utils.timezone import user_local_now, user_timezone


@dataclass(frozen=True, slots=True)
class EnergyBalance:
    recovery_score: float
    total_load: float

    @property
    def balance(self) -> float:
        return round(self.recovery_score - self.total_load, 1)


def calculate_recovery_score(sleep: SleepLog) -> float:
    """Recovery from sleep duration (optimal ~8h) and subjective score (1–10)."""
    hours = (sleep.wake - sleep.bed).total_seconds() / 3600
    duration_part = min(hours / 8.0, 1.25) * 50.0
    quality_part = sleep.score * 5.0
    return round(duration_part + quality_part, 1)


def calculate_activity_load(activity: Activity) -> float:
    """Load = duration (hours) × intensity × weight."""
    hours = activity.duration / 60.0
    return round(hours * activity.intensity * 2.5, 1)


def calculate_total_load(activities: list[Activity]) -> float:
    if not activities:
        return 0.0
    return round(sum(calculate_activity_load(a) for a in activities), 1)


def build_energy_balance(
    sleep: SleepLog | None,
    activities: list[Activity],
) -> EnergyBalance:
    recovery = calculate_recovery_score(sleep) if sleep else 0.0
    load = calculate_total_load(activities)
    return EnergyBalance(recovery_score=recovery, total_load=load)


def interpret_balance(balance: float) -> str:
    if balance >= 40:
        return "💚 Высокий запас — можно планировать нагрузку"
    if balance >= 20:
        return "✅ Нормальный уровень энергии"
    if balance >= 0:
        return "🟡 Энергии хватает, но запас небольшой"
    if balance >= -20:
        return "🟠 Перегруз — лучше снизить активность"
    return "🔴 Сильный дефицит — нужны отдых и полноценный сон"


def resolve_sleep_datetimes(
    wake_day_offset: int,
    bed_hour: int,
    wake_hour: int,
    utc_offset_hours: int,
    bed_minute: int = 0,
    wake_minute: int = 0,
) -> tuple[datetime, datetime]:
    """Собрать bed/wake в локальном времени пользователя и вернуть UTC для БД."""
    tz = user_timezone(utc_offset_hours)
    user_now = user_local_now(utc_offset_hours)
    wake_date = user_now.date() - timedelta(days=wake_day_offset)

    wake = datetime(
        wake_date.year,
        wake_date.month,
        wake_date.day,
        wake_hour,
        wake_minute,
        tzinfo=tz,
    )
    bed = datetime(
        wake_date.year,
        wake_date.month,
        wake_date.day,
        bed_hour,
        bed_minute,
        tzinfo=tz,
    )

    if bed >= wake:
        bed -= timedelta(days=1)

    return bed.astimezone(timezone.utc), wake.astimezone(timezone.utc)
