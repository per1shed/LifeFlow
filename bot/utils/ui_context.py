import asyncio
from collections.abc import Awaitable, Callable, Iterable

from aiogram.exceptions import TelegramBadRequest, TelegramNetworkError
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from bot.config import load_settings
from bot.db.models import User
from bot.db.repository import Repository
from bot.keyboards.keyboards import (
    goal_bed_input_cancel_kb,
    goal_bed_kb,
    goal_wake_input_cancel_kb,
    goal_wake_kb,
    main_menu_kb,
    sleep_manual_input_cancel_kb,
    sleep_menu_kb,
    timezone_hour_kb,
    welcome_kb,
)
from bot.services.sleep_rhythm import build_rhythm_report
from bot.utils.timezone import to_user_local
from bot.texts import (
    GOAL_BED_INPUT_TEXT,
    GOAL_BED_PROMPT,
    GOAL_WAKE_INPUT_TEXT,
    GOAL_WAKE_PROMPT,
    MAIN_MENU_TEXT,
    SLEEP_MANUAL_INTERVAL_TEXT,
    SLEEP_MANUAL_WAKE_TEXT,
    SLEEP_MENU_TEXT,
    TIMEZONE_PROMPT,
    WELCOME_TEXT,
)

UI_MAIN_MENU = "main_menu"
UI_WELCOME = "welcome"
UI_TIMEZONE = "timezone"
UI_GOALS = "goals"
UI_SLEEP = "sleep"
UI_RHYTHM = "rhythm"
UI_GRAPH = "graph"


async def _safe_delete_message(bot, chat_id: int, message_id: int | None) -> None:
    if not message_id:
        return
    try:
        await bot.delete_message(chat_id, message_id)
    except Exception:
        pass


async def _retry_telegram_call(
    fn: Callable[[], Awaitable],
    *,
    attempts: int = 3,
    delay_seconds: float = 0.8,
):
    last_error: Exception | None = None
    for attempt in range(attempts):
        try:
            return await fn()
        except TelegramNetworkError as exc:
            last_error = exc
            if attempt >= attempts - 1:
                break
            await asyncio.sleep(delay_seconds * (attempt + 1))
    if last_error is not None:
        raise last_error
    return await fn()


async def _delete_message_ids(
    bot,
    chat_id: int,
    message_ids: Iterable[int | None],
) -> None:
    seen: set[int] = set()
    for message_id in message_ids:
        if not message_id or message_id in seen:
            continue
        seen.add(message_id)
        await _safe_delete_message(bot, chat_id, message_id)


async def track_ui(
    state: FSMContext,
    message_id: int,
    stage: str,
    *,
    ui_text: str | None = None,
    **params,
) -> None:
    await state.update_data(
        ui_message_id=message_id,
        ui_stage=stage,
        ui_params=params,
        ui_text=ui_text,
    )


async def replace_tracked_ui(
    bot,
    chat_id: int,
    state: FSMContext,
    text: str,
    markup: InlineKeyboardMarkup,
    stage: str,
    *,
    extra_delete_ids: Iterable[int | None] | None = None,
    **params,
) -> int:
    data = await state.get_data()
    tracked_id = data.get("ui_message_id")
    await _delete_message_ids(bot, chat_id, [tracked_id, *(extra_delete_ids or [])])
    sent = await _retry_telegram_call(
        lambda: bot.send_message(chat_id, text, reply_markup=markup),
    )
    await track_ui(state, sent.message_id, stage, ui_text=text, **params)
    return sent.message_id


async def purge_tracked_ui_messages(
    bot,
    chat_id: int,
    state: FSMContext,
    *,
    extra_delete_ids: Iterable[int | None] | None = None,
) -> None:
    data = await state.get_data()
    await _delete_message_ids(bot, chat_id, [data.get("ui_message_id"), *(extra_delete_ids or [])])


async def refresh_tracked_ui(
    bot,
    chat_id: int,
    state: FSMContext,
    db_user: User,
    repo: Repository | None,
) -> None:
    data = await state.get_data()
    stage = data.get("ui_stage")
    if not stage or stage == UI_GRAPH:
        stage = UI_MAIN_MENU
    params = data.get("ui_params") or {}
    text, markup = await build_ui(stage, params, db_user, repo)
    await replace_tracked_ui(bot, chat_id, state, text, markup, stage, **params)


async def apply_ui_from_callback(
    callback: CallbackQuery,
    state: FSMContext,
    text: str,
    markup: InlineKeyboardMarkup,
    stage: str,
    **params,
) -> None:
    if not callback.message:
        return
    try:
        await callback.message.edit_text(text, reply_markup=markup)
        await track_ui(
            state,
            callback.message.message_id,
            stage,
            ui_text=text,
            **params,
        )
        return
    except TelegramBadRequest as exc:
        if "message is not modified" in str(exc).lower():
            await track_ui(
                state,
                callback.message.message_id,
                stage,
                ui_text=text,
                **params,
            )
            return
    except Exception:
        pass
    await replace_tracked_ui(
        callback.bot,
        callback.message.chat.id,
        state,
        text,
        markup,
        stage,
        extra_delete_ids=[callback.message.message_id],
        **params,
    )


async def send_tracked_ui(
    message: Message,
    state: FSMContext,
    text: str,
    markup: InlineKeyboardMarkup,
    stage: str,
    **params,
) -> None:
    await replace_tracked_ui(
        message.bot,
        message.chat.id,
        state,
        text,
        markup,
        stage,
        **params,
    )


async def build_ui(
    stage: str,
    params: dict,
    db_user: User,
    repo: Repository | None,
) -> tuple[str, InlineKeyboardMarkup]:
    if stage == UI_MAIN_MENU:
        return MAIN_MENU_TEXT, main_menu_kb()
    if stage == UI_WELCOME:
        return WELCOME_TEXT, welcome_kb()
    if stage == UI_TIMEZONE:
        return TIMEZONE_PROMPT, timezone_hour_kb()
    if stage == UI_GOALS:
        goal_step = params.get("goal_step")
        if goal_step == "wake":
            return GOAL_WAKE_PROMPT, goal_wake_kb()
        if goal_step == "bed_input":
            return GOAL_BED_INPUT_TEXT, goal_bed_input_cancel_kb()
        if goal_step == "wake_input":
            return GOAL_WAKE_INPUT_TEXT, goal_wake_input_cancel_kb()
        return GOAL_BED_PROMPT, goal_bed_kb()
    if stage == UI_SLEEP:
        manual_step = params.get("manual_step")
        if manual_step == "interval":
            return SLEEP_MANUAL_INTERVAL_TEXT, sleep_manual_input_cancel_kb()
        if manual_step == "wake":
            return SLEEP_MANUAL_WAKE_TEXT, sleep_manual_input_cancel_kb()
        has_open = bool(params.get("has_open"))
        if repo is not None:
            open_sleep = await repo.get_open_sleep(db_user.id)
            has_open = open_sleep is not None
        return SLEEP_MENU_TEXT, sleep_menu_kb(has_open=has_open)
    if stage == UI_RHYTHM and repo is not None and db_user.utc_offset_hours is not None:
        goal = await repo.get_sleep_goal(db_user.id)
        if goal is not None:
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
            return f"{report.text}\n\n{MAIN_MENU_TEXT}", main_menu_kb()
    return MAIN_MENU_TEXT, main_menu_kb()


async def restore_ui_message(
    message: Message,
    state: FSMContext,
    db_user: User,
    repo: Repository | None,
    *,
    notice: str | None = None,
) -> bool:
    data = await state.get_data()
    stage = data.get("ui_stage")
    params = data.get("ui_params") or {}
    if not stage or stage == UI_GRAPH:
        return False

    text, markup = await build_ui(stage, params, db_user, repo)
    full_text = f"{notice}\n\n{text}" if notice else text
    try:
        await message.delete()
    except Exception:
        pass
    await replace_tracked_ui(message.bot, message.chat.id, state, full_text, markup, stage, **params)
    return True
