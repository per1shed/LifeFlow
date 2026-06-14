from datetime import datetime, time, timedelta, timezone

from aiogram import Router
from aiogram.fsm.context import FSMContext
from aiogram.types import BufferedInputFile, CallbackQuery, InputMediaPhoto

from bot.db.models import User
from bot.db.repository import Repository
from bot.handlers import welcome
from bot.keyboards.keyboards import GraphCallback, graph_kb, main_menu_kb
from bot.texts import GRAPH_BUILDING_TEXT, GRAPH_CURRENT_WEEK_ALERT, MAIN_MENU_TEXT
from bot.utils.sleep_graph import (
    day_graph_caption,
    default_day_index,
    local_date_for_day_index,
    local_week_bounds,
    render_day_timeline,
    render_rhythm_stability_graph,
    render_week_sleep_graph,
    rhythm_graph_caption,
    week_graph_caption,
)
from bot.utils.timezone import user_timezone

from bot.utils.ui_context import (
    UI_GRAPH,
    UI_MAIN_MENU,
    purge_tracked_ui_messages,
    replace_tracked_ui,
    track_ui,
)

router = Router(name="graph")


async def _week_range_utc(utc_offset_hours: int, week_offset: int) -> tuple[datetime, datetime]:
    week_start, week_end = local_week_bounds(utc_offset_hours, week_offset)
    tz = user_timezone(utc_offset_hours)
    start = datetime.combine(week_start, time.min, tzinfo=tz).astimezone(timezone.utc)
    end = datetime.combine(week_end + timedelta(days=1), time.min, tzinfo=tz).astimezone(timezone.utc)
    return start, end


async def _build_graph(
    repo: Repository,
    user_id: int,
    utc_offset_hours: int,
    *,
    week_offset: int,
    chart: str,
    day_index: int,
) -> tuple[BufferedInputFile, str]:
    since, until = await _week_range_utc(utc_offset_hours, week_offset)
    sleeps = await repo.get_completed_sleeps_between(user_id, since, until)
    goal = await repo.get_sleep_goal(user_id)
    assert goal is not None

    if chart == "week":
        chart_bytes = render_week_sleep_graph(sleeps, utc_offset_hours, week_offset, goal)
        caption = week_graph_caption(week_offset, utc_offset_hours)
        filename = "week_sleep.png"
    elif chart == "day":
        local_date = local_date_for_day_index(utc_offset_hours, week_offset, day_index)
        day_sleeps = await repo.get_sleeps_overlapping_day(user_id, local_date, utc_offset_hours)
        chart_bytes = render_day_timeline(day_sleeps, local_date, utc_offset_hours)
        caption = day_graph_caption(local_date)
        filename = "day_sleep.png"
    else:
        chart_bytes = render_rhythm_stability_graph(sleeps, goal, utc_offset_hours, week_offset)
        caption = rhythm_graph_caption(week_offset, utc_offset_hours)
        filename = "rhythm.png"

    photo = BufferedInputFile(chart_bytes.read(), filename=filename)
    return photo, caption


async def _update_graph_message(
    callback: CallbackQuery,
    repo: Repository,
    db_user: User,
    state: FSMContext,
    *,
    week_offset: int,
    chart: str,
    day_index: int,
) -> None:
    if not callback.message:
        return
    assert db_user.utc_offset_hours is not None
    photo, caption = await _build_graph(
        repo,
        db_user.id,
        db_user.utc_offset_hours,
        week_offset=week_offset,
        chart=chart,
        day_index=day_index,
    )
    await callback.message.edit_media(
        media=InputMediaPhoto(media=photo, caption=caption),
        reply_markup=graph_kb(
            week_offset=week_offset,
            chart=chart,
            day_index=day_index,
            utc_offset_hours=db_user.utc_offset_hours,
        ),
    )
    await track_ui(
        state,
        callback.message.message_id,
        UI_GRAPH,
        week_offset=week_offset,
        chart=chart,
        day_index=day_index,
    )


async def send_graph(
    callback: CallbackQuery,
    repo: Repository,
    db_user: User,
    state: FSMContext,
) -> None:
    if not callback.message or not await welcome.redirect_if_not_onboarded(callback, db_user, state, repo):
        if callback.message:
            await callback.answer()
        return

    assert db_user.utc_offset_hours is not None
    await callback.answer()
    chat_id = callback.message.chat.id
    await purge_tracked_ui_messages(
        callback.bot,
        chat_id,
        state,
        extra_delete_ids=[callback.message.message_id],
    )

    status_msg = await callback.bot.send_message(chat_id, GRAPH_BUILDING_TEXT)
    day_index = default_day_index(db_user.utc_offset_hours, 0)
    photo, caption = await _build_graph(
        repo,
        db_user.id,
        db_user.utc_offset_hours,
        week_offset=0,
        chart="week",
        day_index=day_index,
    )
    sent = await callback.bot.send_photo(
        chat_id,
        photo,
        caption=caption,
        reply_markup=graph_kb(
            week_offset=0,
            chart="week",
            day_index=day_index,
            utc_offset_hours=db_user.utc_offset_hours,
        ),
    )
    await track_ui(state, sent.message_id, UI_GRAPH, week_offset=0, chart="week", day_index=day_index)
    try:
        await status_msg.delete()
    except Exception:
        pass


@router.callback_query(GraphCallback.filter())
async def graph_callback(
    callback: CallbackQuery,
    callback_data: GraphCallback,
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
    week_offset = callback_data.week_offset
    chart = callback_data.chart
    day_index = callback_data.day_index

    if action == "dismiss":
        try:
            await callback.message.delete()
        except Exception:
            pass
        await replace_tracked_ui(
            callback.bot,
            callback.message.chat.id,
            state,
            MAIN_MENU_TEXT,
            main_menu_kb(),
            UI_MAIN_MENU,
        )
        await callback.answer()
        return

    if action == "prev":
        await callback.answer()
        await _update_graph_message(
            callback, repo, db_user, state,
            week_offset=week_offset - 1,
            chart=chart,
            day_index=day_index,
        )
        return

    if action == "next":
        if week_offset >= 0:
            await callback.answer(GRAPH_CURRENT_WEEK_ALERT, show_alert=True)
            return
        await callback.answer()
        await _update_graph_message(
            callback, repo, db_user, state,
            week_offset=week_offset + 1,
            chart=chart,
            day_index=day_index,
        )
        return

    if action == "chart":
        await callback.answer()
        new_chart = callback_data.chart
        new_day_index = day_index
        if new_chart == "day":
            assert db_user.utc_offset_hours is not None
            new_day_index = default_day_index(db_user.utc_offset_hours, week_offset)
        await _update_graph_message(
            callback, repo, db_user, state,
            week_offset=week_offset,
            chart=new_chart,
            day_index=new_day_index,
        )
        return

    if action == "pick":
        await callback.answer()
        await _update_graph_message(
            callback, repo, db_user, state,
            week_offset=week_offset,
            chart="day",
            day_index=day_index,
        )
        return

    await callback.answer()
