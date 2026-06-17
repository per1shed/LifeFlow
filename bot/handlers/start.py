from aiogram import Router
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot.db.models import User
from bot.db.repository import Repository
from bot.handlers import goals, graph, reminders, rhythm, sleep, timezone, unexpected, welcome
from bot.keyboards.keyboards import MenuCallback, NavCallback, main_menu_kb, sleep_menu_kb
from bot.texts import MAIN_MENU_TEXT, SLEEP_MENU_TEXT
from bot.utils.ui_context import (
    UI_MAIN_MENU,
    UI_SLEEP,
    apply_ui_from_callback,
    send_tracked_ui,
)

router = Router(name="start")


@router.message(CommandStart())
async def cmd_start(
    message: Message,
    db_user: User,
    repo: Repository,
    state: FSMContext,
) -> None:
    # Keep tracked UI metadata so duplicate previous message is removed.
    await state.set_state(None)
    if welcome.user_needs_welcome(db_user):
        await welcome.prompt_welcome_message(message, state)
        return
    if timezone.user_needs_timezone(db_user):
        await timezone.prompt_timezone_message(message, state)
        return
    if await goals.user_needs_goals(repo, db_user.id):
        await goals.prompt_goals_message(message, state)
        return
    await send_tracked_ui(message, state, MAIN_MENU_TEXT, main_menu_kb(), UI_MAIN_MENU)


@router.callback_query(NavCallback.filter())
async def nav_main(callback: CallbackQuery, db_user: User, repo: Repository, state: FSMContext) -> None:
    if not callback.message:
        await callback.answer()
        return
    if not await welcome.redirect_if_not_onboarded(callback, db_user, state, repo):
        return
    await apply_ui_from_callback(
        callback, state, MAIN_MENU_TEXT, main_menu_kb(), UI_MAIN_MENU,
    )
    await callback.answer()


@router.callback_query(MenuCallback.filter())
async def menu_dispatch(
    callback: CallbackQuery,
    callback_data: MenuCallback,
    repo: Repository,
    db_user: User,
    state: FSMContext,
) -> None:
    if not callback.message:
        await callback.answer()
        return
    if not await welcome.redirect_if_not_onboarded(callback, db_user, state, repo):
        return

    action = callback_data.action
    if action == "sleep":
        open_sleep = await repo.get_open_sleep(db_user.id)
        await apply_ui_from_callback(
            callback,
            state,
            SLEEP_MENU_TEXT,
            sleep_menu_kb(has_open=open_sleep is not None),
            UI_SLEEP,
        )
    elif action == "rhythm":
        await rhythm.show_rhythm(callback, repo, db_user, state)
        return
    elif action == "graph":
        await graph.send_graph(callback, repo, db_user, state)
        return

    await callback.answer()


def setup_routers() -> Router:
    root = Router(name="root")
    root.include_router(router)
    root.include_router(welcome.router)
    root.include_router(timezone.router)
    root.include_router(goals.router)
    root.include_router(sleep.router)
    root.include_router(graph.router)
    root.include_router(reminders.router)
    root.include_router(unexpected.router)
    return root
