import json
from dataclasses import dataclass
from pathlib import Path

import joblib
from sklearn.base import RegressorMixin

from bot.ml.constants import FEATURE_VERSION


@dataclass(frozen=True, slots=True)
class StoredSleepModel:
    bed_model: RegressorMixin
    wake_model: RegressorMixin
    bed_mae: float
    wake_mae: float
    sample_count: int


def _model_path(base_dir: Path, user_id: int) -> Path:
    return base_dir / f"sleep_user_{user_id}.joblib"


def _meta_path(base_dir: Path, user_id: int) -> Path:
    return base_dir / f"sleep_user_{user_id}.json"


def save_model(
    base_dir: Path,
    user_id: int,
    *,
    bed_model: RegressorMixin,
    wake_model: RegressorMixin,
    bed_mae: float,
    wake_mae: float,
    sample_count: int,
) -> None:
    base_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "feature_version": FEATURE_VERSION,
        "bed_model": bed_model,
        "wake_model": wake_model,
        "bed_mae": bed_mae,
        "wake_mae": wake_mae,
        "sample_count": sample_count,
    }
    joblib.dump(payload, _model_path(base_dir, user_id))
    _meta_path(base_dir, user_id).write_text(
        json.dumps(
            {
                "bed_mae": bed_mae,
                "wake_mae": wake_mae,
                "sample_count": sample_count,
            }
        ),
        encoding="utf-8",
    )


def load_model(base_dir: Path, user_id: int) -> StoredSleepModel | None:
    path = _model_path(base_dir, user_id)
    if not path.exists():
        return None
    payload = joblib.load(path)
    if payload.get("feature_version") != FEATURE_VERSION:
        delete_model(base_dir, user_id)
        return None
    return StoredSleepModel(
        bed_model=payload["bed_model"],
        wake_model=payload["wake_model"],
        bed_mae=float(payload["bed_mae"]),
        wake_mae=float(payload["wake_mae"]),
        sample_count=int(payload["sample_count"]),
    )


def delete_model(base_dir: Path, user_id: int) -> None:
    for path in (_model_path(base_dir, user_id), _meta_path(base_dir, user_id)):
        if path.exists():
            path.unlink()
