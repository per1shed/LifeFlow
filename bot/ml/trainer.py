from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
from sklearn.linear_model import ElasticNet

from bot.db.models import SleepGoal
from bot.db.repository import Repository
from bot.ml.constants import (
    HOLDOUT_RATIO,
    MIN_HOLDOUT_SAMPLES,
    MIN_ML_SESSIONS,
    MIN_TRAINING_SAMPLES,
    MIN_TRAINING_SCORE,
    MODEL_REGRESSION_TOLERANCE,
    SAMPLE_WEIGHT_HALF_LIFE_DAYS,
)
from bot.ml.evidence import compute_evidence_schedule
from bot.ml.features import (
    build_features_for_context,
    circular_diff_minutes,
    is_valid_training_sleep,
    local_minutes,
    sleep_debt_hours,
)
from bot.ml.storage import delete_model, load_model, save_model


@dataclass(frozen=True, slots=True)
class TrainingResult:
    trained: bool
    session_count: int
    bed_mae: float | None
    wake_mae: float | None


def _evaluate_circular_mae(actual: np.ndarray, predicted: np.ndarray) -> float:
    diffs = [abs(circular_diff_minutes(int(a), int(p))) for a, p in zip(actual, predicted)]
    return float(np.mean(diffs))


def _train_test_split(sample_count: int) -> tuple[np.ndarray, np.ndarray | None]:
    if sample_count < MIN_HOLDOUT_SAMPLES:
        idx = np.arange(sample_count, dtype=np.int64)
        return idx, None
    test_size = max(1, int(round(sample_count * HOLDOUT_RATIO)))
    if sample_count - test_size < 3:
        idx = np.arange(sample_count, dtype=np.int64)
        return idx, None
    split_at = sample_count - test_size
    return np.arange(0, split_at), np.arange(split_at, sample_count)


def _quality_weight(score: float | None) -> float:
    value = score if score is not None else 7.0
    if value >= 8:
        return (value / 10.0) ** 1.6
    if value >= 6:
        return value / 10.0
    return max(0.15, value / 10.0 * 0.45)


def _sample_weights(count: int, scores: list[float | None]) -> np.ndarray:
    if count <= 1:
        recency = np.ones(count, dtype=np.float64)
    else:
        ages = np.arange(count - 1, -1, -1, dtype=np.float64)
        decay = np.log(2.0) / SAMPLE_WEIGHT_HALF_LIFE_DAYS
        recency = np.exp(-decay * ages)
    quality = np.array([_quality_weight(score) for score in scores], dtype=np.float64)
    return recency * quality


def _should_train_on_sleep(sleep) -> bool:
    if not is_valid_training_sleep(sleep):
        return False
    if sleep.score is not None and sleep.score < MIN_TRAINING_SCORE:
        return False
    return True


def _build_evidence_training_matrix(
    completed: list,
    goal: SleepGoal,
    utc_offset_hours: int,
) -> tuple[list, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, list[float | None]] | None:
    features = []
    bed_targets: list[int] = []
    wake_targets: list[int] = []
    evidence_beds: list[int] = []
    evidence_wakes: list[int] = []
    scores: list[float | None] = []

    for index, sleep in enumerate(completed):
        prior = completed[:index]
        if not prior or not _should_train_on_sleep(sleep):
            continue
        debt = sleep_debt_hours(prior, goal, utc_offset_hours)
        evidence = compute_evidence_schedule(
            goal=goal,
            history=prior,
            utc_offset_hours=utc_offset_hours,
            debt_hours=debt,
            at=sleep.bed,
        )
        features.append(
            build_features_for_context(
                goal=goal,
                history=prior,
                utc_offset_hours=utc_offset_hours,
                at=sleep.bed,
            )
        )
        assert sleep.wake is not None
        bed_targets.append(local_minutes(sleep.bed, utc_offset_hours))
        wake_targets.append(local_minutes(sleep.wake, utc_offset_hours))
        evidence_beds.append(evidence.bed_minutes)
        evidence_wakes.append(evidence.wake_minutes)
        scores.append(float(sleep.score) if sleep.score is not None else None)

    if len(features) < MIN_TRAINING_SAMPLES:
        return None

    bed_residual = np.array(
        [circular_diff_minutes(actual, evidence) for actual, evidence in zip(bed_targets, evidence_beds)],
        dtype=np.float64,
    )
    wake_residual = np.array(
        [circular_diff_minutes(actual, evidence) for actual, evidence in zip(wake_targets, evidence_wakes)],
        dtype=np.float64,
    )
    return (
        features,
        bed_residual,
        wake_residual,
        np.array(bed_targets, dtype=np.float64),
        np.array(wake_targets, dtype=np.float64),
        np.array(evidence_beds, dtype=np.float64),
        np.array(evidence_wakes, dtype=np.float64),
        scores,
    )


async def train_user_sleep_model(
    repo: Repository,
    user_id: int,
    utc_offset_hours: int,
    goal: SleepGoal,
    models_dir: Path,
) -> TrainingResult:
    history = await repo.get_all_completed_sleeps(user_id)
    session_count = len(history)

    if session_count < MIN_ML_SESSIONS:
        delete_model(models_dir, user_id)
        await repo.upsert_sleep_ml_profile(
            user_id=user_id,
            session_count=session_count,
            bed_mae=None,
            wake_mae=None,
        )
        return TrainingResult(
            trained=False,
            session_count=session_count,
            bed_mae=None,
            wake_mae=None,
        )

    completed = [sleep for sleep in history if sleep.wake is not None]
    packed = _build_evidence_training_matrix(completed, goal, utc_offset_hours)
    if packed is None:
        delete_model(models_dir, user_id)
        await repo.upsert_sleep_ml_profile(
            user_id=user_id,
            session_count=session_count,
            bed_mae=None,
            wake_mae=None,
        )
        return TrainingResult(
            trained=False,
            session_count=session_count,
            bed_mae=None,
            wake_mae=None,
        )

    features, bed_residual, wake_residual, bed_targets, wake_targets, evidence_beds, evidence_wakes, scores = packed
    x_all = np.vstack([item.to_array() for item in features])

    train_idx, test_idx = _train_test_split(len(features))
    weights = _sample_weights(len(train_idx), [scores[i] for i in train_idx])

    bed_model = ElasticNet(alpha=0.15, l1_ratio=0.08, random_state=42, max_iter=5000)
    wake_model = ElasticNet(alpha=0.15, l1_ratio=0.08, random_state=42, max_iter=5000)
    bed_model.fit(x_all[train_idx], bed_residual[train_idx], sample_weight=weights)
    wake_model.fit(x_all[train_idx], wake_residual[train_idx], sample_weight=weights)

    bed_pred = evidence_beds[train_idx] + bed_model.predict(x_all[train_idx])
    wake_pred = evidence_wakes[train_idx] + wake_model.predict(x_all[train_idx])
    train_bed_mae = _evaluate_circular_mae(bed_targets[train_idx], bed_pred)
    train_wake_mae = _evaluate_circular_mae(wake_targets[train_idx], wake_pred)

    test_bed_mae: float | None = None
    test_wake_mae: float | None = None
    if test_idx is not None:
        bed_test_pred = evidence_beds[test_idx] + bed_model.predict(x_all[test_idx])
        wake_test_pred = evidence_wakes[test_idx] + wake_model.predict(x_all[test_idx])
        test_bed_mae = _evaluate_circular_mae(bed_targets[test_idx], bed_test_pred)
        test_wake_mae = _evaluate_circular_mae(wake_targets[test_idx], wake_test_pred)

    reported_bed_mae = test_bed_mae if test_bed_mae is not None else train_bed_mae
    reported_wake_mae = test_wake_mae if test_wake_mae is not None else train_wake_mae

    old = load_model(models_dir, user_id)
    if (
        old is not None
        and test_bed_mae is not None
        and test_wake_mae is not None
        and (
            test_bed_mae > old.bed_mae * MODEL_REGRESSION_TOLERANCE
            or test_wake_mae > old.wake_mae * MODEL_REGRESSION_TOLERANCE
        )
    ):
        await repo.upsert_sleep_ml_profile(
            user_id=user_id,
            session_count=session_count,
            bed_mae=old.bed_mae,
            wake_mae=old.wake_mae,
        )
        return TrainingResult(
            trained=False,
            session_count=session_count,
            bed_mae=old.bed_mae,
            wake_mae=old.wake_mae,
        )

    save_model(
        models_dir,
        user_id,
        bed_model=bed_model,
        wake_model=wake_model,
        bed_mae=reported_bed_mae,
        wake_mae=reported_wake_mae,
        sample_count=len(features),
    )
    await repo.upsert_sleep_ml_profile(
        user_id=user_id,
        session_count=session_count,
        bed_mae=reported_bed_mae,
        wake_mae=reported_wake_mae,
    )
    return TrainingResult(
        trained=True,
        session_count=session_count,
        bed_mae=reported_bed_mae,
        wake_mae=reported_wake_mae,
    )
