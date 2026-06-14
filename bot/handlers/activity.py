from aiogram import Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery

from bot.db.models import ActivityCategory, User
from bot.db.repository import Repository
from bot.handlers import welcome
from bot.keyboards.keyboards import (
    CATEGORY_LABELS,
    ActivityCallback,
    DURATION_OPTIONS,
    activity_category_kb,
    activity_confirm_kb,
    activity_duration_kb,
    activity_intensity_kb,
    back_to_main_kb,
    main_menu_kb,
)
from bot.texts import (
    ACTIVITY_CATEGORY_TEXT,
    ACTIVITY_SAVED_TEXT,
    MAIN_MENU_TEXT,
    activity_confirm_text,
    activity_duration_text,
    activity_intensity_text,
)
from bot.utils.ui_context import (
    UI_ACTIVITY_CATEGORY,
    UI_ACTIVITY_CONFIRM,
    UI_ACTIVITY_DURATION,
    UI_ACTIVITY_INTENSITY,
    UI_ACTIVITY_SAVED,
    UI_MAIN_MENU,
    apply_ui_from_callback,
)

router = Router(name="activity")


def _duration_label(minutes: int) -> str:
    for value, label in DURATION_OPTIONS:
        if value == minutes:
            return label
    return f"{minutes} мин"


@router.callback_query(ActivityCallback.filter())
async def activity_flow(
    callback: CallbackQuery,
    callback_data: ActivityCallback,
    repo: Repository,
    db_user: User,
    state: FSMContext,
) -> None:
    if not callback.message or not callback.from_user:
        await callback.answer()
        return

    if not await welcome.redirect_if_not_onboarded(callback, db_user, state):
        return

    step = callback_data.step
    category = callback_data.category

    if step == "category":
        await apply_ui_from_callback(
            callback,
            state,
            ACTIVITY_CATEGORY_TEXT,
            activity_category_kb(),
            UI_ACTIVITY_CATEGORY,
        )

    elif step == "duration":
        cat: ActivityCategory = category  # type: ignore[assignment]
        await apply_ui_from_callback(
            callback,
            state,
            activity_duration_text(CATEGORY_LABELS[cat]),
            activity_duration_kb(cat),
            UI_ACTIVITY_DURATION,
            category=cat,
        )

    elif step == "intensity":
        cat = category  # type: ignore[assignment]
        await apply_ui_from_callback(
            callback,
            state,
            activity_intensity_text(
                CATEGORY_LABELS[cat],
                _duration_label(callback_data.duration),
            ),
            activity_intensity_kb(cat, callback_data.duration),
            UI_ACTIVITY_INTENSITY,
            category=cat,
            duration=callback_data.duration,
        )

    elif step == "confirm":
        cat = category  # type: ignore[assignment]
        text = activity_confirm_text(
            CATEGORY_LABELS[cat],
            _duration_label(callback_data.duration),
            callback_data.intensity,
        )
        await apply_ui_from_callback(
            callback,
            state,
            text,
            activity_confirm_kb(
                cat,
                callback_data.duration,
                callback_data.intensity,
            ),
            UI_ACTIVITY_CONFIRM,
            category=cat,
            duration=callback_data.duration,
            intensity=callback_data.intensity,
        )

    elif step == "save":
        user = await repo.get_or_create_user(callback.from_user.id)
        cat = category  # type: ignore[assignment]
        await repo.add_activity(
            user_id=user.id,
            category=cat,
            duration=callback_data.duration,
            intensity=callback_data.intensity,
        )
        await apply_ui_from_callback(
            callback,
            state,
            ACTIVITY_SAVED_TEXT,
            back_to_main_kb(),
            UI_ACTIVITY_SAVED,
        )

    elif step == "cancel":
        await apply_ui_from_callback(
            callback,
            state,
            MAIN_MENU_TEXT,
            main_menu_kb(),
            UI_MAIN_MENU,
        )

    await callback.answer()
