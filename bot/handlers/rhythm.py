from aiogram import Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery

from bot.config import load_settings
from bot.db.models import User
from bot.db.repository import Repository
from bot.handlers import welcome
from bot.keyboards.keyboards import main_menu_kb
from bot.services.sleep_rhythm import build_rhythm_report
from bot.texts import MAIN_MENU_TEXT
from bot.utils.timezone import to_user_local
from bot.utils.ui_context import UI_RHYTHM, apply_ui_from_callback

router = Router(name="rhythm")


async def show_rhythm(
    callback: CallbackQuery,
    repo: Repository,
    db_user: User,
    state: FSMContext,
) -> None:
    if not await welcome.redirect_if_not_onboarded(callback, db_user, state, repo):
        return

    assert db_user.utc_offset_hours is not None
    goal = await repo.get_sleep_goal(db_user.id)
    if goal is None:
        await callback.answer()
        return

    settings = load_settings()
    tracking_start = to_user_local(db_user.created_at, db_user.utc_offset_hours).date()
    report = await build_rhythm_report(
        repo,
        db_user.id,
        db_user.utc_offset_hours,
        goal,
        settings.ml_models_dir,
        tracking_start=tracking_start,
    )
    text = f"{report.text}\n\n{MAIN_MENU_TEXT}"
    await apply_ui_from_callback(
        callback,
        state,
        text,
        main_menu_kb(),
        UI_RHYTHM,
    )
    await callback.answer()
