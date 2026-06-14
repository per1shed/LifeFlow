from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from bot.db.models import SleepGoal, SleepLog
from bot.db.repository import Repository
from bot.ml.features import circular_diff_minutes, minutes_to_label, sleep_debt_hours, target_sleep_hours
from bot.ml.predictor import AdviceSource, get_sleep_schedule_advice
from bot.utils.timezone import to_user_local


@dataclass(frozen=True, slots=True)
class RhythmReport:
    text: str


def _time_label(hour: int, minute: int = 0) -> str:
    return f"{hour:02d}:{minute:02d}"


def _minutes_since_midnight(hour: int, minute: int = 0) -> int:
    return hour * 60 + minute


def _local_time_minutes(dt: datetime, offset: int) -> int:
    local = to_user_local(dt, offset)
    return local.hour * 60 + local.minute


def _circular_diff_minutes(actual: int, target: int) -> int:
    diff = actual - target
    if diff > 12 * 60:
        diff -= 24 * 60
    if diff < -12 * 60:
        diff += 24 * 60
    return diff


def _circular_mean_label(values: list[int]) -> str | None:
    if not values:
        return None
    radians = [math.radians(value / (24 * 60) * 360.0) for value in values]
    sin_mean = sum(math.sin(r) for r in radians) / len(radians)
    cos_mean = sum(math.cos(r) for r in radians) / len(radians)
    if abs(sin_mean) < 1e-9 and abs(cos_mean) < 1e-9:
        return None
    angle = math.degrees(math.atan2(sin_mean, cos_mean)) % 360.0
    minutes = int(round(angle / 360.0 * 24 * 60)) % (24 * 60)
    return minutes_to_label(minutes)


def _avg_deviation_minutes(
    sleeps: list[SleepLog],
    offset: int,
    *,
    field: str,
    target_minutes: int,
) -> float | None:
    values: list[int] = []
    for sleep in sleeps:
        if field == "bed":
            values.append(_local_time_minutes(sleep.bed, offset))
        elif sleep.wake is not None:
            values.append(_local_time_minutes(sleep.wake, offset))
    if not values:
        return None
    diffs = [abs(_circular_diff_minutes(value, target_minutes)) for value in values]
    return round(sum(diffs) / len(diffs), 0)


def _stability_label(bed_dev: float | None, wake_dev: float | None) -> str:
    if bed_dev is None or wake_dev is None:
        return "мало данных"
    spread = max(bed_dev, wake_dev)
    if spread <= 20:
        return "стабильный"
    if spread <= 45:
        return f"умеренный разброс ±{spread:.0f} мин"
    return f"сильный разброс ±{spread:.0f} мин"


def _needs_correction(
    debt: float,
    bed_dev: float | None,
    wake_dev: float | None,
    advice_source: AdviceSource,
) -> bool:
    if debt >= 1.0:
        return True
    if advice_source is not AdviceSource.GOAL:
        return True
    if bed_dev is not None and bed_dev > 40:
        return True
    if wake_dev is not None and wake_dev > 40:
        return True
    return False


def _sleep_window_minutes(bed: int, wake: int) -> int:
    if wake >= bed:
        return wake - bed
    return 24 * 60 - bed + wake


def _nights_to_goal(current_bed: int, goal_bed: int, max_shift: int = 30) -> int:
    diff = abs(circular_diff_minutes(current_bed, goal_bed))
    if diff <= max_shift:
        return 1
    return max(1, (diff + max_shift - 1) // max_shift)


def _correction_lines(
    *,
    advice_bed: str,
    advice_wake: str,
    advice_bed_min: int,
    advice_wake_min: int,
    target_bed: str,
    target_wake: str,
    bed_target_min: int,
    debt: float,
) -> list[str]:
    sleep_hours = round(_sleep_window_minutes(advice_bed_min, advice_wake_min) / 60.0, 1)
    lines = [
        f"🛏 Сегодня лечь: <b>{advice_bed}</b>",
        f"⏰ Завтра встать: <b>{advice_wake}</b>",
        f"💤 ~{sleep_hours:.1f} ч сна — без резких скачков, организм успеет восстановиться",
    ]

    at_goal = advice_bed == target_bed and advice_wake == target_wake
    if at_goal:
        if debt >= 1.0:
            lines.append(f"→ Держитесь {advice_bed} → {advice_wake} 2–3 дня — недосып {debt:.1f} ч уйдёт")
        else:
            lines.append(f"→ Цель достигнута: {target_bed} → {target_wake}")
    else:
        nights = _nights_to_goal(advice_bed_min, bed_target_min)
        if debt >= 1.0:
            lines.append(
                f"→ Держитесь {advice_bed} → {advice_wake} — недосып уйдёт за 2–3 дня, "
                f"к цели {target_bed} → {target_wake} ~{nights} дн."
            )
        else:
            lines.append(
                f"→ Держитесь {advice_bed} → {advice_wake} ~{nights} дн., "
                f"затем к цели {target_bed} → {target_wake}"
            )

    return lines


async def build_rhythm_report(
    repo: Repository,
    user_id: int,
    utc_offset_hours: int,
    goal: SleepGoal,
    models_dir: Path,
    *,
    tracking_start: date | None = None,
) -> RhythmReport:
    now = datetime.now(timezone.utc)
    since = now - timedelta(days=7)
    sleeps = await repo.get_completed_sleeps_between(user_id, since, now)
    open_sleep = await repo.get_open_sleep(user_id)

    target_bed = _time_label(goal.target_bed_hour, goal.target_bed_minute)
    target_wake = _time_label(goal.target_wake_hour, goal.target_wake_minute)
    target_hours = target_sleep_hours(goal)
    debt = sleep_debt_hours(
        sleeps,
        goal,
        utc_offset_hours,
        tracking_start=tracking_start,
    )

    bed_target_min = _minutes_since_midnight(goal.target_bed_hour, goal.target_bed_minute)
    wake_target_min = _minutes_since_midnight(goal.target_wake_hour, goal.target_wake_minute)
    bed_dev = _avg_deviation_minutes(sleeps, utc_offset_hours, field="bed", target_minutes=bed_target_min)
    wake_dev = _avg_deviation_minutes(sleeps, utc_offset_hours, field="wake", target_minutes=wake_target_min)

    advice = await get_sleep_schedule_advice(
        repo,
        user_id,
        utc_offset_hours,
        goal,
        models_dir,
        tracking_start=tracking_start,
    )

    lines = ["🌙 <b>Мой режим</b> (7 дней)", ""]

    if open_sleep:
        bed_local = to_user_local(open_sleep.bed, utc_offset_hours)
        lines.append(f"💤 Сейчас спите с <b>{bed_local.strftime('%H:%M')}</b>")
        lines.append("")

    if not sleeps:
        lines.extend([
            f"🎯 Цель: {target_bed} → {target_wake} ({target_hours:.1f} ч)",
            "",
            "Пока мало данных — отмечайте «Лёг» и «Проснулся»",
        ])
        return RhythmReport(text="\n".join(lines))

    avg_bed = _circular_mean_label([_local_time_minutes(s.bed, utc_offset_hours) for s in sleeps])
    avg_wake = _circular_mean_label([
        _local_time_minutes(s.wake, utc_offset_hours) for s in sleeps if s.wake
    ])
    stability = _stability_label(bed_dev, wake_dev)
    needs_fix = _needs_correction(debt, bed_dev, wake_dev, advice.source)

    lines.append(f"🎯 Цель: {target_bed} → {target_wake} ({target_hours:.1f} ч)")
    if avg_bed and avg_wake:
        lines.append(f"Отбой ~{avg_bed} · Подъём ~{avg_wake} · {stability}")
    lines.append("")

    if debt >= 0.5:
        lines.append(f"❗️❗️❗️ <b>Недосып:</b> {debt:.1f} ч за неделю")
    elif not needs_fix:
        lines.append("✅ <b>Режим в порядке</b>")
    else:
        lines.append("✅ <b>Недосыпа нет</b>")
    lines.append("")

    if needs_fix:
        lines.append("⚠️ <b>Стоит поправить</b>")
        lines.extend(_correction_lines(
            advice_bed=advice.bed_label,
            advice_wake=advice.wake_label,
            advice_bed_min=advice.bed_minutes,
            advice_wake_min=advice.wake_minutes,
            target_bed=target_bed,
            target_wake=target_wake,
            bed_target_min=bed_target_min,
            debt=debt,
        ))

    return RhythmReport(text="\n".join(lines))
