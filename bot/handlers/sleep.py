from datetime import datetime, timezone

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot.config import load_settings
from bot.db.models import SleepLog, User
from bot.db.repository import Repository
from bot.handlers import welcome
from bot.keyboards.keyboards import (
    SleepCallback,
    main_menu_kb,
    sleep_fall_kb,
    sleep_manual_input_cancel_kb,
    sleep_menu_kb,
    sleep_score_kb,
    sleep_wake_type_kb,
)
from bot.services.reminders import refresh_user_reminders, schedule_morning_brief
from bot.ml.trainer import train_user_sleep_model
from bot.states.sleep import SleepManualStates
from bot.texts import (
    FALL_ASLEEP_LABELS,
    MAIN_MENU_TEXT,
    SLEEP_ALREADY_OPEN,
    SLEEP_BED_SAVED,
    SLEEP_FALL_TEXT,
    SLEEP_MANUAL_INTERVAL_ERROR,
    SLEEP_MANUAL_INTERVAL_TEXT,
    SLEEP_MANUAL_TOO_LONG,
    SLEEP_MANUAL_WAKE_BEFORE_BED,
    SLEEP_MANUAL_WAKE_TEXT,
    SLEEP_MANUAL_WAKE_TIME_ERROR,
    SLEEP_MENU_TEXT,
    SLEEP_SAVED_TEXT,
    SLEEP_SCORE_TEXT,
    SLEEP_WAKE_TYPE_TEXT,
    WAKE_TYPE_LABELS,
)
from bot.utils.time_parse import parse_sleep_interval, parse_sleep_moment
from bot.utils.timezone import to_user_local
from bot.utils.ui_context import (
    UI_MAIN_MENU,
    UI_SLEEP,
    apply_ui_from_callback,
    replace_tracked_ui,
)

router = Router(name="sleep")

MAX_SLEEP_HOURS = 20


def _sleep_duration_hours(sleep: SleepLog) -> float:
    assert sleep.wake is not None
    return (sleep.wake - sleep.bed).total_seconds() / 3600


def _format_sleep_saved(
    sleep: SleepLog,
    *,
    score: int,
    fall: str,
    wake_type: str,
    utc_offset_hours: int,
) -> str:
    assert sleep.wake is not None
    bed_local = to_user_local(sleep.bed, utc_offset_hours)
    wake_local = to_user_local(sleep.wake, utc_offset_hours)
    hours = _sleep_duration_hours(sleep)
    return (
        f"{SLEEP_SAVED_TEXT}\n"
        f"{bed_local.strftime('%d.%m %H:%M')} → {wake_local.strftime('%H:%M')} "
        f"({hours:.1f} ч)\n"
        f"⭐ {score}/10 · {FALL_ASLEEP_LABELS[fall]} · {WAKE_TYPE_LABELS[wake_type]}"
    )


async def _train_after_sleep(
    repo: Repository,
    db_user: User,
) -> None:
    assert db_user.utc_offset_hours is not None
    goal = await repo.get_sleep_goal(db_user.id)
    if goal is None:
        return
    settings = load_settings()
    await train_user_sleep_model(
        repo,
        db_user.id,
        db_user.utc_offset_hours,
        goal,
        settings.ml_models_dir,
    )
    await refresh_user_reminders(db_user.id)


async def _prompt_manual_interval(
    target: CallbackQuery | Message,
    state: FSMContext,
    *,
    extra_delete_ids: list[int] | None = None,
) -> None:
    await state.set_state(SleepManualStates.waiting_interval)
    if isinstance(target, CallbackQuery):
        await apply_ui_from_callback(
            target,
            state,
            SLEEP_MANUAL_INTERVAL_TEXT,
            sleep_manual_input_cancel_kb(),
            UI_SLEEP,
            manual_step="interval",
        )
    else:
        await replace_tracked_ui(
            target.bot,
            target.chat.id,
            state,
            SLEEP_MANUAL_INTERVAL_TEXT,
            sleep_manual_input_cancel_kb(),
            UI_SLEEP,
            manual_step="interval",
            extra_delete_ids=extra_delete_ids or [],
        )


async def _prompt_manual_wake(
    target: CallbackQuery | Message,
    state: FSMContext,
    *,
    extra_delete_ids: list[int] | None = None,
) -> None:
    await state.set_state(SleepManualStates.waiting_wake)
    if isinstance(target, CallbackQuery):
        await apply_ui_from_callback(
            target,
            state,
            SLEEP_MANUAL_WAKE_TEXT,
            sleep_manual_input_cancel_kb(),
            UI_SLEEP,
            manual_step="wake",
        )
    else:
        await replace_tracked_ui(
            target.bot,
            target.chat.id,
            state,
            SLEEP_MANUAL_WAKE_TEXT,
            sleep_manual_input_cancel_kb(),
            UI_SLEEP,
            manual_step="wake",
            extra_delete_ids=extra_delete_ids or [],
        )


async def _prompt_sleep_score(
    target: CallbackQuery | Message,
    state: FSMContext,
    sleep_id: int,
    *,
    extra_delete_ids: list[int] | None = None,
) -> None:
    await state.set_state(None)
    if isinstance(target, CallbackQuery):
        await apply_ui_from_callback(
            target,
            state,
            SLEEP_SCORE_TEXT,
            sleep_score_kb(sleep_id),
            UI_SLEEP,
            sleep_id=sleep_id,
        )
    else:
        await replace_tracked_ui(
            target.bot,
            target.chat.id,
            state,
            SLEEP_SCORE_TEXT,
            sleep_score_kb(sleep_id),
            UI_SLEEP,
            sleep_id=sleep_id,
            extra_delete_ids=extra_delete_ids or [],
        )


async def show_sleep_menu(
    callback: CallbackQuery,
    repo: Repository,
    db_user: User,
    state: FSMContext,
) -> None:
    await state.set_state(None)
    open_sleep = await repo.get_open_sleep(db_user.id)
    await apply_ui_from_callback(
        callback,
        state,
        SLEEP_MENU_TEXT,
        sleep_menu_kb(has_open=open_sleep is not None),
        UI_SLEEP,
    )


@router.callback_query(SleepCallback.filter())
async def sleep_callback(
    callback: CallbackQuery,
    callback_data: SleepCallback,
    repo: Repository,
    db_user: User,
    state: FSMContext,
) -> None:
    if not callback.message:
        await callback.answer()
        return

    if not await welcome.redirect_if_not_onboarded(callback, db_user, state, repo):
        return

    assert db_user.utc_offset_hours is not None
    action = callback_data.action

    if action == "bed":
        open_sleep = await repo.get_open_sleep(db_user.id)
        if open_sleep is not None:
            await callback.answer(SLEEP_ALREADY_OPEN, show_alert=True)
            return
        await repo.start_sleep(db_user.id, datetime.now(timezone.utc))
        text = f"{SLEEP_BED_SAVED}\n\n{MAIN_MENU_TEXT}"
        await apply_ui_from_callback(
            callback,
            state,
            text,
            main_menu_kb(),
            UI_MAIN_MENU,
        )
        await callback.answer("Сон начат")
        return

    if action == "cancel_open":
        await repo.cancel_open_sleep(db_user.id)
        await show_sleep_menu(callback, repo, db_user, state)
        await callback.answer("Отменено")
        return

    if action == "manual":
        open_sleep = await repo.get_open_sleep(db_user.id)
        await state.update_data(manual_bed=None, manual_wake=None)
        if open_sleep is not None:
            await state.update_data(
                sleep_id=open_sleep.id,
                manual_bed=open_sleep.bed.isoformat(),
            )
            await _prompt_manual_wake(callback, state)
        else:
            await state.update_data(sleep_id=0)
            await _prompt_manual_interval(callback, state)
        await callback.answer()
        return

    if action == "manual_back":
        await state.update_data(
            manual_bed=None,
            manual_wake=None,
            sleep_id=None,
            pending_score=None,
            pending_fall=None,
        )
        await show_sleep_menu(callback, repo, db_user, state)
        await callback.answer()
        return

    if action == "wake":
        open_sleep = await repo.get_open_sleep(db_user.id)
        if open_sleep is None:
            await state.update_data(sleep_id=0, manual_bed=None, manual_wake=None)
            await _prompt_manual_interval(callback, state)
            await callback.answer("Сначала укажите время сна", show_alert=True)
            return
        await _prompt_sleep_score(callback, state, open_sleep.id)
        await callback.answer()
        return

    if action == "score":
        sleep_id = callback_data.sleep_id
        score = callback_data.score
        await apply_ui_from_callback(
            callback,
            state,
            SLEEP_FALL_TEXT,
            sleep_fall_kb(sleep_id, score),
            UI_SLEEP,
            sleep_id=sleep_id,
            pending_score=score,
        )
        await callback.answer()
        return

    if action == "fall":
        sleep_id = callback_data.sleep_id
        score = callback_data.score
        fall = callback_data.fall
        await apply_ui_from_callback(
            callback,
            state,
            SLEEP_WAKE_TYPE_TEXT,
            sleep_wake_type_kb(sleep_id, score, fall),
            UI_SLEEP,
            sleep_id=sleep_id,
            pending_score=score,
            pending_fall=fall,
        )
        await callback.answer()
        return

    if action == "wake_type":
        sleep_id = callback_data.sleep_id
        score = callback_data.score
        fall = callback_data.fall
        wake_type = callback_data.wake_type
        data = await state.get_data()

        manual_wake_raw = data.get("manual_wake")
        wake = (
            datetime.fromisoformat(manual_wake_raw)
            if manual_wake_raw
            else datetime.now(timezone.utc)
        )

        if sleep_id:
            sleep = await repo.complete_sleep(
                sleep_id,
                wake=wake,
                score=score,
                fall_asleep=fall,  # type: ignore[arg-type]
                wake_type=wake_type,  # type: ignore[arg-type]
            )
        else:
            manual_bed_raw = data.get("manual_bed")
            if not manual_bed_raw:
                await callback.answer("Не удалось определить время отбоя", show_alert=True)
                return
            bed = datetime.fromisoformat(manual_bed_raw)
            sleep = await repo.complete_sleep_with_bed(
                db_user.id,
                bed=bed,
                wake=wake,
                score=score,
                fall_asleep=fall,  # type: ignore[arg-type]
                wake_type=wake_type,  # type: ignore[arg-type]
            )

        detail = _format_sleep_saved(
            sleep,
            score=score,
            fall=fall,
            wake_type=wake_type,
            utc_offset_hours=db_user.utc_offset_hours,
        )
        await _train_after_sleep(repo, db_user)
        await schedule_morning_brief(
            user_id=db_user.id,
            telegram_id=db_user.telegram_id,
            wake_at_utc=wake,
        )
        text = f"{detail}\n\n{MAIN_MENU_TEXT}"
        await state.update_data(
            manual_bed=None,
            manual_wake=None,
            sleep_id=None,
            pending_score=None,
            pending_fall=None,
        )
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


@router.message(SleepManualStates.waiting_interval, F.text, ~F.text.startswith("/"))
async def sleep_manual_interval_input(
    message: Message,
    state: FSMContext,
    db_user: User,
) -> None:
    if not message.text:
        return

    assert db_user.utc_offset_hours is not None
    parsed = parse_sleep_interval(
        message.text,
        db_user.utc_offset_hours,
        max_hours=MAX_SLEEP_HOURS,
    )
    if parsed is None:
        await replace_tracked_ui(
            message.bot,
            message.chat.id,
            state,
            SLEEP_MANUAL_INTERVAL_ERROR,
            sleep_manual_input_cancel_kb(),
            UI_SLEEP,
            manual_step="interval",
            extra_delete_ids=[message.message_id],
        )
        return

    bed, wake = parsed
    await state.update_data(
        manual_bed=bed.isoformat(),
        manual_wake=wake.isoformat(),
        sleep_id=0,
    )
    await _prompt_sleep_score(message, state, 0, extra_delete_ids=[message.message_id])


@router.message(SleepManualStates.waiting_wake, F.text, ~F.text.startswith("/"))
async def sleep_manual_wake_input(
    message: Message,
    state: FSMContext,
    db_user: User,
) -> None:
    if not message.text:
        return

    assert db_user.utc_offset_hours is not None
    data = await state.get_data()
    sleep_id = int(data.get("sleep_id") or 0)
    bed_raw = data.get("manual_bed")
    not_before = datetime.fromisoformat(bed_raw) if bed_raw else None

    wake = parse_sleep_moment(
        message.text,
        db_user.utc_offset_hours,
        not_before=not_before,
        require_date=True,
    )
    if wake is None:
        error_text = SLEEP_MANUAL_WAKE_TIME_ERROR
    elif not_before is not None and wake <= not_before:
        error_text = SLEEP_MANUAL_WAKE_BEFORE_BED
    elif not_before is not None and (wake - not_before).total_seconds() / 3600 > MAX_SLEEP_HOURS:
        error_text = SLEEP_MANUAL_TOO_LONG
    else:
        error_text = None

    if error_text is not None:
        await replace_tracked_ui(
            message.bot,
            message.chat.id,
            state,
            error_text,
            sleep_manual_input_cancel_kb(),
            UI_SLEEP,
            manual_step="wake",
            extra_delete_ids=[message.message_id],
        )
        return

    await state.update_data(manual_wake=wake.isoformat())
    await _prompt_sleep_score(message, state, sleep_id, extra_delete_ids=[message.message_id])
