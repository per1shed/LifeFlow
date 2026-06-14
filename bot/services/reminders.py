from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path

from aiogram import Bot
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from bot.db.models import UserReminderSettings
from bot.db.repository import Repository
from bot.keyboards.keyboards import reminder_dismiss_kb
from bot.ml.predictor import get_sleep_schedule_advice
from bot.texts import REMINDER_BED_TEXT
from bot.utils.timezone import to_user_local

logger = logging.getLogger(__name__)

BED_REMINDER_MINUTES_BEFORE = 30

_scheduler: AsyncIOScheduler | None = None
_bot: Bot | None = None
_repo: Repository | None = None
_models_dir: Path | None = None


def _local_to_utc_hour_minute(hour: int, minute: int, utc_offset_hours: int) -> tuple[int, int]:
    total = hour * 60 + minute - utc_offset_hours * 60
    total %= 24 * 60
    return total // 60, total % 60


def _bed_reminder_local_time(bed_hour: int, bed_minute: int) -> tuple[int, int]:
    total = (bed_hour * 60 + bed_minute - BED_REMINDER_MINUTES_BEFORE) % (24 * 60)
    return total // 60, total % 60


def _job_id(user_id: int) -> str:
    return f"reminder_bed_{user_id}"


async def _send_bed_reminder(telegram_id: int, bed_label: str) -> None:
    if _bot is None:
        return
    try:
        await _bot.send_message(
            telegram_id,
            REMINDER_BED_TEXT.format(bed=bed_label),
            reply_markup=reminder_dismiss_kb(),
        )
    except Exception:
        logger.exception("Не удалось отправить напоминание об отбое user=%s", telegram_id)


async def _resolve_advised_bed(settings: UserReminderSettings) -> tuple[int, int, str]:
    if _repo is None or _models_dir is None:
        hour = settings.target_bed_hour
        minute = settings.target_bed_minute
        return hour, minute, f"{hour:02d}:{minute:02d}"

    goal = await _repo.get_sleep_goal(settings.user_id)
    if goal is None:
        hour = settings.target_bed_hour
        minute = settings.target_bed_minute
        return hour, minute, f"{hour:02d}:{minute:02d}"

    tracking_start = to_user_local(
        settings.user_created_at,
        settings.utc_offset_hours,
    ).date()
    advice = await get_sleep_schedule_advice(
        _repo,
        settings.user_id,
        settings.utc_offset_hours,
        goal,
        _models_dir,
        tracking_start=tracking_start,
    )
    return (
        advice.bed_minutes // 60,
        advice.bed_minutes % 60,
        advice.bed_label,
    )


async def _schedule_user(scheduler: AsyncIOScheduler, settings: UserReminderSettings) -> None:
    bed_hour, bed_minute, bed_label = await _resolve_advised_bed(settings)
    reminder_hour, reminder_minute = _bed_reminder_local_time(bed_hour, bed_minute)
    utc_hour, utc_minute = _local_to_utc_hour_minute(
        reminder_hour,
        reminder_minute,
        settings.utc_offset_hours,
    )

    scheduler.add_job(
        _send_bed_reminder,
        CronTrigger(hour=utc_hour, minute=utc_minute, timezone=timezone.utc),
        args=[settings.telegram_id, bed_label],
        id=_job_id(settings.user_id),
        replace_existing=True,
    )


async def refresh_user_reminders(user_id: int) -> None:
    if _scheduler is None or _repo is None:
        return
    job_id = _job_id(user_id)
    if _scheduler.get_job(job_id) is not None:
        _scheduler.remove_job(job_id)
    users = await _repo.list_reminder_users()
    match = next((item for item in users if item.user_id == user_id), None)
    if match is not None:
        await _schedule_user(_scheduler, match)


async def init_reminders(bot: Bot, repo: Repository, models_dir: Path) -> AsyncIOScheduler:
    global _scheduler, _bot, _repo, _models_dir
    _bot = bot
    _repo = repo
    _models_dir = models_dir
    scheduler = AsyncIOScheduler(timezone=timezone.utc)
    users = await repo.list_reminder_users()
    for settings in users:
        await _schedule_user(scheduler, settings)
    scheduler.start()
    _scheduler = scheduler
    logger.info("⏰ Напоминания об отбое — %s пользователей", len(users))
    return scheduler
