from __future__ import annotations

import json
import math
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any

from bot.db.models import SleepGoal, SleepLog
from bot.ml.features import (
    circular_diff_minutes,
    local_minutes,
    minutes_since_midnight,
    minutes_to_label,
    round_minutes,
    sleep_debt_hours,
    target_sleep_hours,
)

_EVIDENCE_PATH = Path(__file__).resolve().parent / "data" / "sleep_evidence.json"


@lru_cache(maxsize=1)
def load_evidence() -> dict[str, Any]:
    with _EVIDENCE_PATH.open(encoding="utf-8") as handle:
        return json.load(handle)


@dataclass(frozen=True, slots=True)
class EvidenceSchedule:
    bed_minutes: int
    wake_minutes: int
    sleep_need_hours: float
    reasons: tuple[str, ...]


def _circular_mean_minutes(values: list[int]) -> int | None:
    if not values:
        return None
    radians = [math.radians(value / (24 * 60) * 360.0) for value in values]
    sin_mean = sum(math.sin(r) for r in radians) / len(radians)
    cos_mean = sum(math.cos(r) for r in radians) / len(radians)
    if abs(sin_mean) < 1e-9 and abs(cos_mean) < 1e-9:
        return None
    angle = math.degrees(math.atan2(sin_mean, cos_mean)) % 360.0
    return int(round(angle / 360.0 * 24 * 60)) % (24 * 60)


def _recent_sleeps_before(
    sleeps: list[SleepLog],
    before: datetime,
    *,
    days: int = 14,
) -> list[SleepLog]:
    since = before - timedelta(days=days)
    return [
        sleep for sleep in sleeps
        if sleep.wake is not None and since <= sleep.wake < before
    ]


def _estimate_sleep_need_hours(
    goal: SleepGoal,
    recent: list[SleepLog],
    evidence: dict[str, Any],
) -> float:
    bounds = evidence["adult_sleep_hours"]
    goal_hours = target_sleep_hours(goal)

    good_threshold = evidence["quality"]["good_score_threshold"]
    good_durations = [
        (sleep.wake - sleep.bed).total_seconds() / 3600
        for sleep in recent
        if sleep.wake is not None and sleep.score is not None and sleep.score >= good_threshold
    ]
    if len(good_durations) >= 3:
        good_durations.sort()
        personal = good_durations[len(good_durations) // 2]
        return round(
            max(bounds["min"], min(bounds["max"], personal)),
            1,
        )

    if recent:
        durations = [
            (sleep.wake - sleep.bed).total_seconds() / 3600
            for sleep in recent
            if sleep.wake is not None
        ]
        if durations:
            durations.sort()
            personal = durations[len(durations) // 2]
            return round(
                max(bounds["min"], min(bounds["max"], (personal + goal_hours) / 2)),
                1,
            )

    return round(
        max(bounds["min"], min(bounds["max"], goal_hours)),
        1,
    )


def _wake_anchor_minutes(
    goal: SleepGoal,
    recent: list[SleepLog],
    utc_offset_hours: int,
    evidence: dict[str, Any],
) -> tuple[int, list[str]]:
    goal_wake = minutes_since_midnight(goal.target_wake_hour, goal.target_wake_minute)
    reasons: list[str] = []

    wake_values = [
        local_minutes(sleep.wake, utc_offset_hours)
        for sleep in recent
        if sleep.wake is not None
    ]
    habitual_wake = _circular_mean_minutes(wake_values)

    anchor = goal_wake
    if habitual_wake is not None:
        habitual_diff = abs(circular_diff_minutes(habitual_wake, goal_wake))
        if habitual_diff <= evidence["stability"]["stable_deviation_minutes"]:
            anchor = habitual_wake
            reasons.append("Подъём привязан к вашему стабильному ритму")

    if not reasons:
        reasons.append("Фиксированный подъём — ключ к восстановлению ритма (CBT-I)")

    return anchor, reasons


def _sleep_window_minutes(bed: int, wake: int) -> int:
    if wake >= bed:
        return wake - bed
    return 24 * 60 - bed + wake


def _evening_minutes(minutes: int) -> int:
    return minutes if minutes >= 18 * 60 else minutes + 24 * 60


def _earlier_bed(a: int, b: int) -> int:
    return a if _evening_minutes(a) <= _evening_minutes(b) else b


def _later_bed(a: int, b: int) -> int:
    return a if _evening_minutes(a) >= _evening_minutes(b) else b


def _gradual_bed_toward_goal(habitual_bed: int, goal_bed: int, max_shift: int) -> int:
    diff = circular_diff_minutes(habitual_bed, goal_bed)
    if abs(diff) <= max_shift:
        return goal_bed
    if diff > 0:
        return (habitual_bed - max_shift) % (24 * 60)
    return (habitual_bed + max_shift) % (24 * 60)


def _nights_to_goal(current_bed: int, goal_bed: int, max_shift: int) -> int:
    diff = abs(circular_diff_minutes(current_bed, goal_bed))
    if diff <= max_shift:
        return 1
    return max(1, (diff + max_shift - 1) // max_shift)


def _ensure_min_sleep_window(
    bed: int,
    wake: int,
    sleep_need_hours: float,
    wind_down: int,
) -> int:
    need_minutes = int(round(sleep_need_hours * 60)) + wind_down
    while _sleep_window_minutes(bed, wake) < need_minutes:
        bed = (bed - 15) % (24 * 60)
    return bed


def _limit_bed_shift_from_habitual(
    bed: int,
    habitual_bed: int | None,
    max_shift_minutes: int,
) -> int:
    if habitual_bed is None:
        return bed
    diff = circular_diff_minutes(bed, habitual_bed)
    if abs(diff) <= max_shift_minutes:
        return bed
    if diff > 0:
        return (habitual_bed + max_shift_minutes) % (24 * 60)
    return (habitual_bed - max_shift_minutes) % (24 * 60)


def _adaptive_min_awake_hours(
    *,
    circadian_cfg: dict[str, Any],
    last_sleep_hours: float | None,
    debt_hours: float,
) -> float:
    min_hours = float(circadian_cfg.get("min_awake_hours_before_bed_min", 10.0))
    max_hours = float(circadian_cfg.get("min_awake_hours_before_bed_max", 14.0))

    effective = max_hours
    short_sleep_threshold = float(circadian_cfg.get("short_sleep_relax_threshold_hours", 6.0))
    short_sleep_relax = float(circadian_cfg.get("short_sleep_relax_hours", 2.0))
    debt_relax_threshold = float(circadian_cfg.get("debt_relax_threshold_hours", 2.0))
    debt_relax = float(circadian_cfg.get("debt_relax_hours", 1.5))

    if last_sleep_hours is not None and last_sleep_hours <= short_sleep_threshold:
        effective -= short_sleep_relax
    if debt_hours >= debt_relax_threshold:
        effective -= debt_relax

    return max(min_hours, min(max_hours, effective))


def _plan_bed_wake(
    *,
    goal: SleepGoal,
    recent: list[SleepLog],
    utc_offset_hours: int,
    sleep_need: float,
    wake_anchor: int,
    debt_hours: float,
    evidence: dict[str, Any],
) -> tuple[int, int, tuple[str, ...]]:
    wind_down = evidence["wind_down_minutes"]
    circadian = evidence["circadian"]
    max_shift_advance = int(circadian.get("max_daily_bed_shift_advance_minutes", 15))
    max_shift_delay = int(circadian.get("max_daily_bed_shift_delay_minutes", 30))
    goal_bed = minutes_since_midnight(goal.target_bed_hour, goal.target_bed_minute)
    goal_wake = minutes_since_midnight(goal.target_wake_hour, goal.target_wake_minute)

    bed_values = [local_minutes(sleep.bed, utc_offset_hours) for sleep in recent]
    habitual_bed = _circular_mean_minutes(bed_values)
    last_wake_local = None
    last_sleep_hours = None
    if recent:
        last = recent[-1]
        if last.wake is not None:
            last_wake_local = local_minutes(last.wake, utc_offset_hours)
            last_sleep_hours = (last.wake - last.bed).total_seconds() / 3600.0

    sleep_minutes = int(round(sleep_need * 60))
    bed_from_wake = (wake_anchor - sleep_minutes - wind_down) % (24 * 60)

    max_shift = max_shift_advance
    if habitual_bed is not None:
        # Phase delay (later bedtime) is usually easier than phase advance.
        if circular_diff_minutes(habitual_bed, goal_bed) > 0:
            max_shift = max_shift_advance
        else:
            max_shift = max_shift_delay

    if habitual_bed is not None:
        step_bed = _gradual_bed_toward_goal(habitual_bed, goal_bed, max_shift)
        need_minutes = sleep_minutes + wind_down
        if _sleep_window_minutes(step_bed, wake_anchor) >= need_minutes:
            if circular_diff_minutes(habitual_bed, goal_bed) > 0:
                bed_minutes = _later_bed(step_bed, bed_from_wake)
            else:
                bed_minutes = _earlier_bed(step_bed, bed_from_wake)
        else:
            bed_minutes = bed_from_wake
    else:
        bed_minutes = _earlier_bed(bed_from_wake, goal_bed)

    extra_reasons: list[str] = []

    # If user woke very late (e.g., 18:00), do not suggest an unrealistically early bedtime.
    if last_wake_local is not None:
        min_awake_hours = _adaptive_min_awake_hours(
            circadian_cfg=circadian,
            last_sleep_hours=last_sleep_hours,
            debt_hours=debt_hours,
        )
        min_awake_minutes = int(round(min_awake_hours * 60))
        earliest_bed = (last_wake_local + min_awake_minutes) % (24 * 60)
        # Compare on an evening-first axis.
        if _evening_minutes(bed_minutes) < _evening_minutes(earliest_bed):
            bed_minutes = earliest_bed
            extra_reasons.append(
                f"После позднего подъёма держим минимум ~{min_awake_hours:.1f} ч бодрствования (адаптивно)"
            )

    debt_cfg = evidence["debt_recovery"]
    if debt_hours >= debt_cfg["min_debt_hours_for_adjustment"]:
        bed_advance = min(
            debt_cfg["max_bed_advance_minutes_per_night"],
            int(debt_hours * debt_cfg["bed_advance_minutes_per_debt_hour"]),
        )
        bed_minutes = (bed_minutes - bed_advance) % (24 * 60)
        extra_reasons.append(
            f"Недосып {debt_hours:.1f} ч — сегодня отбой на {bed_advance} мин раньше, "
            "но полный сон сохраняется"
        )

    bed_minutes = _ensure_min_sleep_window(bed_minutes, wake_anchor, sleep_need, wind_down)
    # Hard safety: never jump bedtime too far from habitual rhythm in one day.
    bed_limited = _limit_bed_shift_from_habitual(
        bed_minutes,
        habitual_bed,
        max_shift,
    )
    if bed_limited != bed_minutes and habitual_bed is not None:
        bed_minutes = bed_limited
        extra_reasons.append(
            f"Сдвиг ограничен до {max_shift} мин/сутки, чтобы засыпание было реалистичным"
        )

    bed_minutes = round_minutes(bed_minutes)
    wake_minutes = round_minutes(wake_anchor)

    if habitual_bed is not None and circular_diff_minutes(habitual_bed, goal_bed) > max_shift:
        nights = _nights_to_goal(bed_minutes, goal_bed, max_shift)
        if abs(circular_diff_minutes(habitual_bed, goal_bed)) >= 180:
            extra_reasons.append("При сдвиге >3 ч чаще работает шаг 15 мин каждые 2–3 дня (а не каждый день)")
        extra_reasons.append(
            f"Постепенно к цели {minutes_to_label(goal_bed)} → {minutes_to_label(goal_wake)} "
            f"— шаг ~{max_shift} мин/ночь, ~{nights} дн."
        )

    planned_hours = round(_sleep_window_minutes(bed_minutes, wake_minutes) / 60.0, 1)
    extra_reasons.append(
        f"Сегодня: лечь {minutes_to_label(bed_minutes)}, встать {minutes_to_label(wake_minutes)} "
        f"({planned_hours:.1f} ч сна)"
    )

    return bed_minutes, wake_minutes, tuple(extra_reasons)


def compute_evidence_schedule(
    *,
    goal: SleepGoal,
    history: list[SleepLog],
    utc_offset_hours: int,
    debt_hours: float,
    at: datetime | None = None,
    tracking_start: date | None = None,
) -> EvidenceSchedule:
    evidence = load_evidence()
    now = at or datetime.now(timezone.utc)
    recent = _recent_sleeps_before(history, now, days=14)

    sleep_need = _estimate_sleep_need_hours(goal, recent, evidence)
    wake_anchor, wake_reasons = _wake_anchor_minutes(
        goal,
        recent,
        utc_offset_hours,
        evidence=evidence,
    )

    bed_minutes, wake_minutes, plan_reasons = _plan_bed_wake(
        goal=goal,
        recent=recent,
        utc_offset_hours=utc_offset_hours,
        sleep_need=sleep_need,
        wake_anchor=wake_anchor,
        debt_hours=debt_hours,
        evidence=evidence,
    )

    reasons = [
        f"Потребность во сне: ~{sleep_need:.1f} ч",
        *wake_reasons,
        *plan_reasons,
    ]

    hard_ratio = (
        sum(1 for sleep in recent if sleep.fall_asleep == "hard") / len(recent)
        if recent else 0.0
    )
    if hard_ratio >= 0.4:
        bed_minutes = round_minutes((bed_minutes - 15) % (24 * 60))
        bed_minutes = _ensure_min_sleep_window(
            bed_minutes,
            wake_minutes,
            sleep_need,
            evidence["wind_down_minutes"],
        )
        reasons = (
            *reasons,
            "Часто тяжело засыпаете — отбой сдвинут на 15 мин раньше",
        )

    return EvidenceSchedule(
        bed_minutes=bed_minutes,
        wake_minutes=wake_minutes,
        sleep_need_hours=sleep_need,
        reasons=reasons,
    )
