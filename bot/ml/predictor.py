from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import Enum
from pathlib import Path

from bot.db.models import SleepGoal
from bot.db.repository import Repository
from bot.ml.constants import (
    DEBT_ML_THRESHOLD_HOURS,
    MAX_ML_BED_SHIFT_MINUTES,
    MAX_ML_WAKE_SHIFT_MINUTES,
    MIN_ML_SESSIONS,
    ML_CONFIDENT_MAE_MINUTES,
)
from bot.ml.evidence import compute_evidence_schedule
from bot.ml.features import (
    build_features_for_context,
    circular_diff_minutes,
    local_minutes,
    minutes_since_midnight,
    minutes_to_label,
    round_minutes,
    sleep_debt_hours,
)
from bot.ml.storage import load_model


class AdviceSource(str, Enum):
    GOAL = "goal"
    EVIDENCE = "evidence"
    ML = "ml"


@dataclass(frozen=True, slots=True)
class SleepScheduleAdvice:
    bed_minutes: int
    wake_minutes: int
    source: AdviceSource
    debt_hours: float
    sleep_need_hours: float
    reasons: tuple[str, ...]
    bed_mae: float | None
    wake_mae: float | None
    sessions_until_ml: int
    training_samples: int | None = None

    @property
    def bed_label(self) -> str:
        return minutes_to_label(self.bed_minutes)

    @property
    def wake_label(self) -> str:
        return minutes_to_label(self.wake_minutes)

    @property
    def accuracy_label(self) -> str | None:
        if self.bed_mae is None or self.wake_mae is None:
            return None
        avg = (self.bed_mae + self.wake_mae) / 2
        if avg <= 25:
            tier = "высокая"
        elif avg <= 45:
            tier = "средняя"
        else:
            tier = "низкая"
        return (
            f"{tier} (отбой ±{self.bed_mae:.0f} мин · "
            f"подъём ±{self.wake_mae:.0f} мин)"
        )


def _clamp_shift(residual: float, limit: int) -> int:
    return max(-limit, min(limit, int(round(residual))))


def _ml_is_confident(bed_mae: float | None, wake_mae: float | None) -> bool:
    if bed_mae is None or wake_mae is None:
        return False
    return bed_mae <= ML_CONFIDENT_MAE_MINUTES and wake_mae <= ML_CONFIDENT_MAE_MINUTES


def _schedule_unstable(features) -> bool:
    return features.bed_std_min > 45 or features.wake_std_min > 45


def _last_night_far_from_goal(
    history,
    goal: SleepGoal,
    utc_offset_hours: int,
    threshold_minutes: int = 45,
) -> bool:
    if not history:
        return False
    last = next((sleep for sleep in reversed(history) if sleep.wake is not None), None)
    if last is None:
        return False
    goal_bed = minutes_since_midnight(goal.target_bed_hour, goal.target_bed_minute)
    goal_wake = minutes_since_midnight(goal.target_wake_hour, goal.target_wake_minute)
    last_bed = local_minutes(last.bed, utc_offset_hours)
    last_wake = local_minutes(last.wake, utc_offset_hours)
    return (
        abs(circular_diff_minutes(last_bed, goal_bed)) > threshold_minutes
        or abs(circular_diff_minutes(last_wake, goal_wake)) > threshold_minutes
    )


async def get_sleep_schedule_advice(
    repo: Repository,
    user_id: int,
    utc_offset_hours: int,
    goal: SleepGoal,
    models_dir: Path,
    *,
    tracking_start: date | None = None,
) -> SleepScheduleAdvice:
    history = await repo.get_all_completed_sleeps(user_id)
    debt = sleep_debt_hours(
        history,
        goal,
        utc_offset_hours,
        tracking_start=tracking_start,
    )
    goal_bed = minutes_since_midnight(goal.target_bed_hour, goal.target_bed_minute)
    goal_wake = minutes_since_midnight(goal.target_wake_hour, goal.target_wake_minute)
    sessions_until_ml = max(0, MIN_ML_SESSIONS - len(history))

    evidence = compute_evidence_schedule(
        goal=goal,
        history=history,
        utc_offset_hours=utc_offset_hours,
        debt_hours=debt,
        tracking_start=tracking_start,
    )
    features = build_features_for_context(
        goal=goal,
        history=history,
        utc_offset_hours=utc_offset_hours,
        tracking_start=tracking_start,
    )

    if (
        debt < DEBT_ML_THRESHOLD_HOURS
        and not _schedule_unstable(features)
        and not _last_night_far_from_goal(history, goal, utc_offset_hours)
    ):
        return SleepScheduleAdvice(
            bed_minutes=goal_bed,
            wake_minutes=goal_wake,
            source=AdviceSource.GOAL,
            debt_hours=debt,
            sleep_need_hours=evidence.sleep_need_hours,
            reasons=(
                "Недосыпа нет — придерживайтесь цели",
                f"Потребность во сне: ~{evidence.sleep_need_hours:.1f} ч",
            ),
            bed_mae=None,
            wake_mae=None,
            sessions_until_ml=sessions_until_ml,
        )

    base_bed = evidence.bed_minutes
    base_wake = evidence.wake_minutes
    reasons = evidence.reasons
    if debt < DEBT_ML_THRESHOLD_HOURS and _schedule_unstable(features):
        reasons = (
            *reasons,
            f"Режим нестабилен (отбой ±{features.bed_std_min:.0f} мин · "
            f"подъём ±{features.wake_std_min:.0f} мин) — нужна коррекция",
        )

    profile = await repo.get_sleep_ml_profile(user_id)
    stored = load_model(models_dir, user_id)
    bed_mae = profile.bed_mae if profile else (stored.bed_mae if stored else None)
    wake_mae = profile.wake_mae if profile else (stored.wake_mae if stored else None)
    training_samples = stored.sample_count if stored else None

    if len(history) < MIN_ML_SESSIONS or stored is None or not _ml_is_confident(bed_mae, wake_mae):
        extra = reasons
        if len(history) >= MIN_ML_SESSIONS and stored is None:
            extra = (*reasons, "Персональная модель обучается на ваших удачных ночах")
        return SleepScheduleAdvice(
            bed_minutes=base_bed,
            wake_minutes=base_wake,
            source=AdviceSource.EVIDENCE,
            debt_hours=debt,
            sleep_need_hours=evidence.sleep_need_hours,
            reasons=extra,
            bed_mae=bed_mae,
            wake_mae=wake_mae,
            sessions_until_ml=sessions_until_ml,
            training_samples=training_samples,
        )

    bed_adj = _clamp_shift(
        float(stored.bed_model.predict(features.to_array().reshape(1, -1))[0]),
        MAX_ML_BED_SHIFT_MINUTES,
    )
    wake_adj = _clamp_shift(
        float(stored.wake_model.predict(features.to_array().reshape(1, -1))[0]),
        MAX_ML_WAKE_SHIFT_MINUTES,
    )
    bed_min = round_minutes(base_bed + bed_adj)
    wake_min = round_minutes(base_wake + wake_adj)

    ml_reasons = (
        *reasons,
        "Уточнено по вашим удачным ночам (оценка ≥5, без выбросов)",
    )
    if bed_adj or wake_adj:
        ml_reasons = (
            *ml_reasons,
            f"Коррекция: отбой {bed_adj:+d} мин · подъём {wake_adj:+d} мин",
        )

    return SleepScheduleAdvice(
        bed_minutes=bed_min,
        wake_minutes=wake_min,
        source=AdviceSource.ML,
        debt_hours=debt,
        sleep_need_hours=evidence.sleep_need_hours,
        reasons=ml_reasons,
        bed_mae=bed_mae,
        wake_mae=wake_mae,
        sessions_until_ml=0,
        training_samples=training_samples,
    )
