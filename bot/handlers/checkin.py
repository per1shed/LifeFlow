from aiogram import Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery

from bot.config import load_settings
from bot.db.models import User
from bot.db.repository import Repository
from bot.handlers import welcome
from bot.keyboards.keyboards import CheckinCallback, checkin_kb, main_menu_kb
from bot.ml.predictor import predict_energy_now
from bot.ml.stages import MLStage, STAGE_LABELS
from bot.ml.trainer import train_user_model
from bot.texts import CHECKIN_PROMPT, MAIN_MENU_TEXT
from bot.utils.ui_context import UI_CHECKIN, UI_MAIN_MENU, apply_ui_from_callback

router = Router(name="checkin")


def _format_model_compare(predicted: float | None, score: int) -> str:
    if predicted is None:
        return ""

    predicted_score = predicted / 10.0
    diff_points = score * 10 - predicted
    line = f"\n🎯 Модель оценивала <b>{predicted_score:.1f}/10</b>"
    if abs(diff_points) >= 5:
        line += f" · разница {diff_points:+.0f} баллов"
    return line


@router.callback_query(CheckinCallback.filter())
async def save_checkin(
    callback: CallbackQuery,
    callback_data: CheckinCallback,
    repo: Repository,
    db_user: User,
    state: FSMContext,
) -> None:
    if not callback.message:
        await callback.answer()
        return

    if not await welcome.redirect_if_not_onboarded(callback, db_user, state):
        return

    assert db_user.utc_offset_hours is not None
    settings = load_settings()
    predicted = await predict_energy_now(
        repo,
        db_user.id,
        db_user.utc_offset_hours,
        settings.ml_models_dir,
    )

    await repo.add_checkin(db_user.id, callback_data.score)
    result = await train_user_model(repo, db_user.id, settings.ml_models_dir)

    stage_note = ""
    if result.trained:
        stage_label = STAGE_LABELS[MLStage(result.profile.stage)]
        stage_note = f"\n<i>Модель обновлена · {stage_label}</i>"

    compare_note = _format_model_compare(predicted, callback_data.score)
    text = (
        f"✅ Энергия <b>{callback_data.score}/10</b> записана"
        f"{compare_note}{stage_note}\n\n{MAIN_MENU_TEXT}"
    )
    await apply_ui_from_callback(
        callback,
        state,
        text,
        main_menu_kb(),
        UI_MAIN_MENU,
    )
    await callback.answer()


async def prompt_checkin(callback: CallbackQuery, state: FSMContext) -> None:
    if callback.message:
        await apply_ui_from_callback(
            callback,
            state,
            CHECKIN_PROMPT,
            checkin_kb(),
            UI_CHECKIN,
        )
