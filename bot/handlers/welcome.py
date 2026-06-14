from aiogram import Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot.db.models import User
from bot.db.repository import Repository
from bot.handlers import goals, timezone
from bot.keyboards.keyboards import WelcomeCallback, main_menu_kb, welcome_kb
from bot.texts import MAIN_MENU_TEXT, WELCOME_TEXT
from bot.utils.ui_context import (
    UI_MAIN_MENU,
    UI_WELCOME,
    apply_ui_from_callback,
    send_tracked_ui,
)

router = Router(name="welcome")


def user_needs_welcome(user: User) -> bool:
    return not user.welcome_seen


async def prompt_welcome(callback: CallbackQuery, state: FSMContext) -> None:
    if callback.message:
        await apply_ui_from_callback(
            callback, state, WELCOME_TEXT, welcome_kb(), UI_WELCOME,
        )


async def prompt_welcome_message(message: Message, state: FSMContext) -> None:
    await send_tracked_ui(message, state, WELCOME_TEXT, welcome_kb(), UI_WELCOME)


async def redirect_if_not_onboarded(
    callback: CallbackQuery,
    db_user: User,
    state: FSMContext,
    repo: Repository,
) -> bool:
    if user_needs_welcome(db_user):
        await prompt_welcome(callback, state)
        await callback.answer()
        return False
    if timezone.user_needs_timezone(db_user):
        await timezone.prompt_timezone(callback, state)
        await callback.answer()
        return False
    if await goals.user_needs_goals(repo, db_user.id):
        await goals.prompt_goals(callback, state)
        await callback.answer()
        return False
    return True


@router.callback_query(WelcomeCallback.filter())
async def welcome_continue(
    callback: CallbackQuery,
    repo: Repository,
    db_user: User,
    state: FSMContext,
) -> None:
    if not callback.message:
        await callback.answer()
        return

    user = await repo.mark_welcome_seen(db_user.id)
    if timezone.user_needs_timezone(user):
        await timezone.prompt_timezone(callback, state)
    elif await goals.user_needs_goals(repo, user.id):
        await goals.prompt_goals(callback, state)
    else:
        await apply_ui_from_callback(
            callback, state, MAIN_MENU_TEXT, main_menu_kb(), UI_MAIN_MENU,
        )
    await callback.answer()
