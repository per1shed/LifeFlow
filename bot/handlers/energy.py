from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery

from bot.config import load_settings
from bot.db.models import User
from bot.db.repository import Repository
from bot.handlers import welcome
from bot.keyboards.keyboards import back_to_main_kb
from bot.ml.predictor import build_energy_report
from bot.services.energy_service import format_energy_report
from bot.utils.ui_context import UI_ENERGY, apply_ui_from_callback


async def show_energy_status(
    callback: CallbackQuery,
    repo: Repository,
    db_user: User,
    state: FSMContext,
) -> None:
    if not callback.message or not callback.from_user:
        await callback.answer()
        return

    if not await welcome.redirect_if_not_onboarded(callback, db_user, state):
        return

    assert db_user.utc_offset_hours is not None
    settings = load_settings()
    report = await build_energy_report(
        repo,
        db_user.id,
        db_user.utc_offset_hours,
        settings.ml_models_dir,
    )
    text = format_energy_report(report)

    await apply_ui_from_callback(
        callback,
        state,
        text,
        back_to_main_kb(),
        UI_ENERGY,
    )
    await callback.answer()
