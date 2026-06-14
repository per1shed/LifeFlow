from datetime import datetime, timedelta, timezone


def user_timezone(offset_hours: int) -> timezone:
    return timezone(timedelta(hours=offset_hours))


def infer_utc_offset_hours(local_hour: int, utc_now: datetime | None = None) -> int:
    """Определить смещение UTC по текущему локальному часу (без минут)."""
    now = utc_now or datetime.now(timezone.utc)
    diff = local_hour - now.hour
    if diff > 12:
        diff -= 24
    elif diff < -12:
        diff += 24
    return diff


def format_utc_offset(offset_hours: int) -> str:
    if offset_hours >= 0:
        return f"UTC+{offset_hours}"
    return f"UTC{offset_hours}"


def user_local_now(offset_hours: int) -> datetime:
    return datetime.now(timezone.utc).astimezone(user_timezone(offset_hours))


def utc_now_minus_hours_for_user(hours: int, offset_hours: int) -> datetime:
    """Момент in UTC, соответствующий «N часов назад» в локальном времени пользователя."""
    local_now = user_local_now(offset_hours)
    return (local_now - timedelta(hours=hours)).astimezone(timezone.utc)


def to_user_local(dt: datetime, offset_hours: int) -> datetime:
    return dt.astimezone(user_timezone(offset_hours))
