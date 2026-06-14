from aiogram import Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot.db.models import User
from bot.db.repository import Repository
from bot.keyboards.keyboards import (
    GoalCallback,
    goal_bed_input_cancel_kb,
    goal_bed_kb,
    goal_wake_input_cancel_kb,
    goal_wake_kb,
    main_menu_kb,
)
from bot.services.reminders import refresh_user_reminders
from bot.states.goals import GoalStates
from bot.texts import (
    GOAL_BED_INPUT_TEXT,
    GOAL_BED_PROMPT,
    GOAL_TIME_INPUT_ERROR,
    GOAL_WAKE_INPUT_TEXT,
    GOAL_WAKE_PROMPT,
    MAIN_MENU_TEXT,
    goal_saved_text,
)
from bot.utils.time_parse import parse_time_hhmm
from bot.utils.ui_context import (
    UI_GOALS,
    UI_MAIN_MENU,
    apply_ui_from_callback,
    replace_tracked_ui,
    send_tracked_ui,
)

router = Router(name="goals")


async def user_needs_goals(repo: Repository, user_id: int) -> bool:
    return await repo.get_sleep_goal(user_id) is None


async def prompt_goals(target: CallbackQuery, state: FSMContext) -> None:
    if target.message:
        await state.set_state(None)
        await apply_ui_from_callback(
            target,
            state,
            GOAL_BED_PROMPT,
            goal_bed_kb(),
            UI_GOALS,
            goal_step="bed",
        )


async def prompt_goals_message(message: Message, state: FSMContext) -> None:
    await state.set_state(None)
    await send_tracked_ui(message, state, GOAL_BED_PROMPT, goal_bed_kb(), UI_GOALS, goal_step="bed")


async def _show_wake_step(
    target: CallbackQuery | Message,
    state: FSMContext,
    *,
    extra_delete_ids: list[int] | None = None,
) -> None:
    await state.set_state(None)
    if isinstance(target, CallbackQuery):
        assert target.message
        await apply_ui_from_callback(
            target,
            state,
            GOAL_WAKE_PROMPT,
            goal_wake_kb(),
            UI_GOALS,
            goal_step="wake",
        )
    else:
        await replace_tracked_ui(
            target.bot,
            target.chat.id,
            state,
            GOAL_WAKE_PROMPT,
            goal_wake_kb(),
            UI_GOALS,
            goal_step="wake",
            extra_delete_ids=extra_delete_ids or [],
        )


@router.callback_query(GoalCallback.filter())
async def goal_callback(
    callback: CallbackQuery,
    callback_data: GoalCallback,
    repo: Repository,
    db_user: User,
    state: FSMContext,
) -> None:
    if not callback.message:
        await callback.answer()
        return

    data = await state.get_data()
    step = callback_data.step

    if step == "bed":
        await state.update_data(goal_bed_hour=callback_data.hour, goal_bed_minute=0)
        await _show_wake_step(callback, state)
        await callback.answer()
        return

    if step == "bed_input":
        await state.set_state(GoalStates.waiting_bed_time)
        await apply_ui_from_callback(
            callback,
            state,
            GOAL_BED_INPUT_TEXT,
            goal_bed_input_cancel_kb(),
            UI_GOALS,
            goal_step="bed_input",
        )
        await callback.answer()
        return

    if step == "bed_back":
        await state.set_state(None)
        await apply_ui_from_callback(
            callback,
            state,
            GOAL_BED_PROMPT,
            goal_bed_kb(),
            UI_GOALS,
            goal_step="bed",
        )
        await callback.answer()
        return

    if step == "wake_input":
        await state.set_state(GoalStates.waiting_wake_time)
        await apply_ui_from_callback(
            callback,
            state,
            GOAL_WAKE_INPUT_TEXT,
            goal_wake_input_cancel_kb(),
            UI_GOALS,
            goal_step="wake_input",
        )
        await callback.answer()
        return

    if step == "wake_back":
        await state.set_state(None)
        await apply_ui_from_callback(
            callback,
            state,
            GOAL_WAKE_PROMPT,
            goal_wake_kb(),
            UI_GOALS,
            goal_step="wake",
        )
        await callback.answer()
        return

    if step == "wake":
        bed_hour = int(data.get("goal_bed_hour", 23))
        bed_minute = int(data.get("goal_bed_minute", 0))
        assert db_user.utc_offset_hours is not None
        await repo.upsert_sleep_goal(
            db_user.id,
            target_bed_hour=bed_hour,
            target_bed_minute=bed_minute,
            target_wake_hour=callback_data.hour,
            target_wake_minute=0,
        )
        await refresh_user_reminders(db_user.id)
        bed = f"{bed_hour:02d}:{bed_minute:02d}"
        wake = f"{callback_data.hour:02d}:00"
        text = f"{goal_saved_text(bed, wake)}\n\n{MAIN_MENU_TEXT}"
        await state.set_state(None)
        await apply_ui_from_callback(
            callback,
            state,
            text,
            main_menu_kb(),
            UI_MAIN_MENU,
        )
        await callback.answer()
        return

    await callback.answer()


@router.message(GoalStates.waiting_bed_time)
async def goal_bed_time_input(
    message: Message,
    state: FSMContext,
) -> None:
    if not message.text:
        return

    parsed = parse_time_hhmm(message.text)
    if parsed is None:
        await replace_tracked_ui(
            message.bot,
            message.chat.id,
            state,
            GOAL_TIME_INPUT_ERROR,
            goal_bed_input_cancel_kb(),
            UI_GOALS,
            goal_step="bed_input",
            extra_delete_ids=[message.message_id],
        )
        return

    hour, minute = parsed
    await state.update_data(goal_bed_hour=hour, goal_bed_minute=minute)
    await _show_wake_step(message, state, extra_delete_ids=[message.message_id])


@router.message(GoalStates.waiting_wake_time)
async def goal_wake_time_input(
    message: Message,
    state: FSMContext,
    repo: Repository,
    db_user: User,
) -> None:
    if not message.text:
        return

    parsed = parse_time_hhmm(message.text)
    if parsed is None:
        await replace_tracked_ui(
            message.bot,
            message.chat.id,
            state,
            GOAL_TIME_INPUT_ERROR,
            goal_wake_input_cancel_kb(),
            UI_GOALS,
            goal_step="wake_input",
            extra_delete_ids=[message.message_id],
        )
        return

    data = await state.get_data()
    bed_hour = int(data.get("goal_bed_hour", 23))
    bed_minute = int(data.get("goal_bed_minute", 0))
    wake_hour, wake_minute = parsed
    assert db_user.utc_offset_hours is not None

    await repo.upsert_sleep_goal(
        db_user.id,
        target_bed_hour=bed_hour,
        target_bed_minute=bed_minute,
        target_wake_hour=wake_hour,
        target_wake_minute=wake_minute,
    )
    await refresh_user_reminders(db_user.id)

    bed = f"{bed_hour:02d}:{bed_minute:02d}"
    wake = f"{wake_hour:02d}:{wake_minute:02d}"
    text = f"{goal_saved_text(bed, wake)}\n\n{MAIN_MENU_TEXT}"
    await state.set_state(None)
    await replace_tracked_ui(
        message.bot,
        message.chat.id,
        state,
        text,
        main_menu_kb(),
        UI_MAIN_MENU,
        extra_delete_ids=[message.message_id],
    )
