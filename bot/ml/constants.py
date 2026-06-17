from pathlib import Path

MIN_ML_SESSIONS = 7
DEBT_ML_THRESHOLD_HOURS = 1.0
FEATURE_VERSION = 4
HOLDOUT_RATIO = 0.2
MIN_HOLDOUT_SAMPLES = 8
MODEL_REGRESSION_TOLERANCE = 1.1
SAMPLE_WEIGHT_HALF_LIFE_DAYS = 21.0
TIME_ROUND_MINUTES = 5
MAX_ML_BED_SHIFT_MINUTES = 45
MAX_ML_WAKE_SHIFT_MINUTES = 45
ML_CONFIDENT_MAE_MINUTES = 45
MIN_TRAINING_SCORE = 5
MIN_SLEEP_DURATION_HOURS = 3.0
MAX_SLEEP_DURATION_HOURS = 14.0
MIN_TRAINING_SAMPLES = 5

FEATURE_NAMES: tuple[str, ...] = (
    "target_bed_min",
    "target_wake_min",
    "sleep_debt_7d",
    "sleep_debt_3d",
    "avg_bed_sin",
    "avg_bed_cos",
    "avg_wake_sin",
    "avg_wake_cos",
    "bed_std_min",
    "wake_std_min",
    "avg_duration_h",
    "last_duration_h",
    "avg_score",
    "last_score",
    "bed_weekday",
    "wake_weekday",
    "is_weekend",
    "hard_sleep_ratio",
    "alarm_wake_ratio",
    "sessions_7d",
)

EVIDENCE_DATA_PATH = Path(__file__).resolve().parent / "data" / "sleep_evidence.json"
