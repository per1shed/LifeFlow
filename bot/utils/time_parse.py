import re
from datetime import datetime, timedelta, timezone

from bot.utils.timezone import to_user_local, user_local_now, user_timezone


_TIME_PATTERN = re.compile(r"^(\d{1,2}):(\d{2})$")
_DATE_TIME_PATTERN = re.compile(
    r"^(\d{1,2})\.(\d{1,2})(?:\.(\d{4}))?\s+(\d{1,2}):(\d{2})$",
)


def parse_time_hhmm(value: str) -> tuple[int, int] | None:
    match = _TIME_PATTERN.match(value.strip())
    if match is None:
        return None

    hour = int(match.group(1))
    minute = int(match.group(2))
    if hour > 23 or minute > 59:
        return None

    return hour, minute


def parse_sleep_moment(
    value: str,
    utc_offset_hours: int,
    *,
    not_before: datetime | None = None,
    require_date: bool = False,
) -> datetime | None:
    text = value.strip()
    tz = user_timezone(utc_offset_hours)
    local_now = user_local_now(utc_offset_hours)

    date_match = _DATE_TIME_PATTERN.match(text)
    if date_match:
        day = int(date_match.group(1))
        month = int(date_match.group(2))
        year_text = date_match.group(3)
        hour = int(date_match.group(4))
        minute = int(date_match.group(5))
        if hour > 23 or minute > 59:
            return None
        year = int(year_text) if year_text else local_now.year
        try:
            local_dt = datetime(year, month, day, hour, minute, tzinfo=tz)
        except ValueError:
            return None
        if year_text is None and local_dt.date() > local_now.date():
            try:
                local_dt = datetime(year - 1, month, day, hour, minute, tzinfo=tz)
            except ValueError:
                return None
    elif require_date:
        return None
    else:
        parsed = parse_time_hhmm(text)
        if parsed is None:
            return None
        hour, minute = parsed
        if not_before is None:
            local_dt = local_now.replace(hour=hour, minute=minute, second=0, microsecond=0)
            if local_dt > local_now:
                local_dt -= timedelta(days=1)
        else:
            not_before_local = to_user_local(not_before, utc_offset_hours)
            local_dt = not_before_local.replace(
                hour=hour,
                minute=minute,
                second=0,
                microsecond=0,
            )
            if local_dt <= not_before_local:
                local_dt += timedelta(days=1)
            while local_dt > local_now:
                local_dt -= timedelta(days=1)
                if local_dt <= not_before_local:
                    return None

    utc_dt = local_dt.astimezone(timezone.utc)
    if utc_dt > datetime.now(timezone.utc) + timedelta(minutes=5):
        return None
    if not_before is not None and utc_dt <= not_before:
        return None
    return utc_dt


def parse_sleep_interval(
    value: str,
    utc_offset_hours: int,
    *,
    max_hours: float = 20.0,
) -> tuple[datetime, datetime] | None:
    parts = re.split(r"\s*[-–—]\s*", value.strip(), maxsplit=1)
    if len(parts) != 2:
        return None

    bed = parse_sleep_moment(parts[0], utc_offset_hours, require_date=True)
    if bed is None:
        return None

    wake = parse_sleep_moment(parts[1], utc_offset_hours, require_date=True, not_before=bed)
    if wake is None:
        return None

    duration_hours = (wake - bed).total_seconds() / 3600
    if duration_hours <= 0 or duration_hours > max_hours:
        return None

    return bed, wake
