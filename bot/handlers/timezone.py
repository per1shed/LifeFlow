from aiogram import Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot.db.models import User
from bot.db.repository import Repository
from bot.handlers import goals
from bot.keyboards.keyboards import TimezoneCallback, main_menu_kb, timezone_hour_kb
from bot.texts import GOAL_BED_PROMPT, MAIN_MENU_TEXT, TIMEZONE_PROMPT, timezone_saved_text
from bot.utils.ui_context import (
    UI_GOALS,
    UI_MAIN_MENU,
    UI_TIMEZONE,
    apply_ui_from_callback,
    send_tracked_ui,
)

router = Router(name="timezone")


async def prompt_timezone(target: CallbackQuery, state: FSMContext) -> None:
    if target.message:
        await apply_ui_from_callback(
            target, state, TIMEZONE_PROMPT, timezone_hour_kb(), UI_TIMEZONE,
        )


async def prompt_timezone_message(message: Message, state: FSMContext) -> None:
    await send_tracked_ui(message, state, TIMEZONE_PROMPT, timezone_hour_kb(), UI_TIMEZONE)


def user_needs_timezone(user: User | None) -> bool:
    return user is None or user.utc_offset_hours is None


@router.callback_query(TimezoneCallback.filter())
async def set_timezone(
    callback: CallbackQuery,
    callback_data: TimezoneCallback,
    repo: Repository,
    db_user: User,
    state: FSMContext,
) -> None:
    if not callback.message:
        await callback.answer()
        return

    from bot.utils.timezone import infer_utc_offset_hours

    offset = infer_utc_offset_hours(callback_data.hour)
    await repo.set_user_timezone(db_user.id, offset)

    if await goals.user_needs_goals(repo, db_user.id):
        text = f"{timezone_saved_text(offset)}\n\n{GOAL_BED_PROMPT}"
        from bot.keyboards.keyboards import goal_bed_kb

        await apply_ui_from_callback(
            callback, state, text, goal_bed_kb(), UI_GOALS, goal_step="bed",
        )
    else:
        text = f"{timezone_saved_text(offset)}\n\n{MAIN_MENU_TEXT}"
        await apply_ui_from_callback(
            callback, state, text, main_menu_kb(), UI_MAIN_MENU,
        )
    await callback.answer()
