from dataclasses import dataclass
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True, slots=True)
class Settings:
    bot_token: str
    database_url: str
    telegram_proxy: str | None
    ml_models_dir: Path


def load_settings() -> Settings:
    bot_token = os.getenv("BOT_TOKEN", "")
    database_url = os.getenv("DATABASE_URL", "")
    telegram_proxy = os.getenv("TELEGRAM_PROXY") or None
    ml_models_dir = Path(os.getenv("ML_MODELS_DIR", "/app/data/models"))
    if not bot_token:
        raise ValueError("BOT_TOKEN is not set")
    if not database_url:
        raise ValueError("DATABASE_URL is not set")
    return Settings(
        bot_token=bot_token,
        database_url=database_url,
        telegram_proxy=telegram_proxy,
        ml_models_dir=ml_models_dir,
    )
