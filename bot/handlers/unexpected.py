from aiogram import F, Router
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from bot.db.models import User
from bot.db.repository import Repository
from bot.handlers import goals, timezone, welcome
from bot.keyboards.keyboards import goal_bed_kb, main_menu_kb, timezone_hour_kb, welcome_kb
from bot.states.goals import GoalStates
from bot.states.sleep import SleepManualStates
from bot.texts import GOAL_BED_PROMPT, MAIN_MENU_TEXT, TIMEZONE_PROMPT, UNEXPECTED_INPUT_TEXT, WELCOME_TEXT
from bot.utils.ui_context import (
    UI_GOALS,
    UI_MAIN_MENU,
    UI_TIMEZONE,
    UI_WELCOME,
    restore_ui_message,
    send_tracked_ui,
)

router = Router(name="unexpected")


@router.message(
    ~F.text.startswith("/"),
    ~StateFilter(GoalStates.waiting_bed_time),
    ~StateFilter(GoalStates.waiting_wake_time),
    ~StateFilter(SleepManualStates.waiting_interval),
    ~StateFilter(SleepManualStates.waiting_wake),
)
async def handle_unexpected_message(
    message: Message,
    state: FSMContext,
    db_user: User,
    repo: Repository,
) -> None:
    restored = await restore_ui_message(
        message,
        state,
        db_user,
        repo,
        notice=UNEXPECTED_INPUT_TEXT,
    )
    if restored:
        return

    try:
        await message.delete()
    except Exception:
        pass

    if welcome.user_needs_welcome(db_user):
        await send_tracked_ui(message, state, WELCOME_TEXT, welcome_kb(), UI_WELCOME)
        return

    if timezone.user_needs_timezone(db_user):
        await send_tracked_ui(message, state, TIMEZONE_PROMPT, timezone_hour_kb(), UI_TIMEZONE)
        return

    if await goals.user_needs_goals(repo, db_user.id):
        await send_tracked_ui(message, state, GOAL_BED_PROMPT, goal_bed_kb(), UI_GOALS, goal_step="bed")
        return

    await send_tracked_ui(
        message,
        state,
        f"{UNEXPECTED_INPUT_TEXT}\n\n{MAIN_MENU_TEXT}",
        main_menu_kb(),
        UI_MAIN_MENU,
    )
