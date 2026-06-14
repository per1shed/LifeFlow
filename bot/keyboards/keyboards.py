from datetime import datetime, timedelta

from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from bot.utils.sleep_graph import WEEKDAY_SHORT, local_week_bounds

BTN_STYLE_PRIMARY = "primary"
BTN_STYLE_DANGER = "danger"
BTN_STYLE_SUCCESS = "success"

SCORES = list(range(1, 11))
TARGET_BED_HOURS = [21, 22, 23, 0, 1]
TARGET_WAKE_HOURS = [5, 6, 7, 8, 9, 10]
RECENT_BED_HOURS = list(range(0, 24))


class MenuCallback(CallbackData, prefix="m"):
    action: str  # sleep | rhythm | graph


class NavCallback(CallbackData, prefix="n"):
    target: str  # main


class GraphCallback(CallbackData, prefix="g"):
    action: str  # dismiss | prev | next | chart | pick
    week_offset: int = 0
    day_index: int = 0
    chart: str = "week"  # week | day | rhythm


class WelcomeCallback(CallbackData, prefix="w"):
    action: str  # ok


class TimezoneCallback(CallbackData, prefix="tz"):
    hour: int


class GoalCallback(CallbackData, prefix="go"):
    step: str  # bed | wake | bed_input | wake_input | bed_back | wake_back
    hour: int = 0


class SleepCallback(CallbackData, prefix="s"):
    action: str  # bed | wake | score | fall | wake_type | cancel_open | manual | manual_back
    sleep_id: int = 0
    score: int = 0
    fall: str = ""
    wake_type: str = ""
    hour: int = -1


class ReminderCallback(CallbackData, prefix="r"):
    action: str  # dismiss


def reminder_dismiss_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(
        text="Понятно",
        callback_data=ReminderCallback(action="dismiss").pack(),
        style=BTN_STYLE_PRIMARY,
    )
    return builder.as_markup()


def main_menu_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(
        text="Отметить сон",
        callback_data=MenuCallback(action="sleep").pack(),
        style=BTN_STYLE_PRIMARY,
    )
    builder.button(
        text="Мой режим",
        callback_data=MenuCallback(action="rhythm").pack(),
        style=BTN_STYLE_PRIMARY,
    )
    builder.button(
        text="График",
        callback_data=MenuCallback(action="graph").pack(),
        style=BTN_STYLE_PRIMARY,
    )
    builder.adjust(1)
    return builder.as_markup()


def back_to_main_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(
        text="← Меню",
        callback_data=NavCallback(target="main").pack(),
        style=BTN_STYLE_PRIMARY,
    )
    return builder.as_markup()


def welcome_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(
        text="Понятно",
        callback_data=WelcomeCallback(action="ok").pack(),
        style=BTN_STYLE_PRIMARY,
    )
    return builder.as_markup()


def timezone_hour_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for hour in range(24):
        builder.button(
            text=f"{hour:02d}:00",
            callback_data=TimezoneCallback(hour=hour).pack(),
            style=BTN_STYLE_PRIMARY,
        )
    builder.adjust(6)
    return builder.as_markup()


def goal_bed_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for hour in TARGET_BED_HOURS:
        builder.button(
            text=f"{hour:02d}:00",
            callback_data=GoalCallback(step="bed", hour=hour).pack(),
            style=BTN_STYLE_PRIMARY,
        )
    builder.button(
        text="✏️ Своё время",
        callback_data=GoalCallback(step="bed_input").pack(),
        style=BTN_STYLE_PRIMARY,
    )
    builder.adjust(3, 1)
    return builder.as_markup()


def goal_wake_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for hour in TARGET_WAKE_HOURS:
        builder.button(
            text=f"{hour:02d}:00",
            callback_data=GoalCallback(step="wake", hour=hour).pack(),
            style=BTN_STYLE_PRIMARY,
        )
    builder.button(
        text="✏️ Своё время",
        callback_data=GoalCallback(step="wake_input").pack(),
        style=BTN_STYLE_PRIMARY,
    )
    builder.adjust(3, 3, 1)
    return builder.as_markup()


def goal_bed_input_cancel_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(
        text="← Назад",
        callback_data=GoalCallback(step="bed_back").pack(),
        style=BTN_STYLE_DANGER,
    )
    return builder.as_markup()


def goal_wake_input_cancel_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(
        text="← Назад",
        callback_data=GoalCallback(step="wake_back").pack(),
        style=BTN_STYLE_DANGER,
    )
    return builder.as_markup()


def sleep_menu_kb(*, has_open: bool) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(
        text="Лёг сейчас",
        callback_data=SleepCallback(action="bed").pack(),
        style=BTN_STYLE_PRIMARY,
    )
    builder.button(
        text="Проснулся сейчас",
        callback_data=SleepCallback(action="wake").pack(),
        style=BTN_STYLE_PRIMARY,
    )
    builder.button(
        text="✏️ Ввести вручную",
        callback_data=SleepCallback(action="manual").pack(),
        style=BTN_STYLE_PRIMARY,
    )
    if has_open:
        builder.button(
            text="Отменить текущий сон",
            callback_data=SleepCallback(action="cancel_open").pack(),
            style=BTN_STYLE_DANGER,
        )
    builder.button(
        text="← Меню",
        callback_data=NavCallback(target="main").pack(),
        style=BTN_STYLE_PRIMARY,
    )
    builder.adjust(1)
    return builder.as_markup()


def sleep_manual_input_cancel_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(
        text="← Назад",
        callback_data=SleepCallback(action="manual_back").pack(),
        style=BTN_STYLE_DANGER,
    )
    return builder.as_markup()


def _sleep_score_style(score: int) -> str:
    if score <= 2:
        return BTN_STYLE_DANGER
    if score >= 9:
        return BTN_STYLE_SUCCESS
    return BTN_STYLE_PRIMARY


def sleep_score_kb(sleep_id: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for score in SCORES:
        builder.button(
            text=str(score),
            callback_data=SleepCallback(action="score", score=score, sleep_id=sleep_id).pack(),
            style=_sleep_score_style(score),
        )
    builder.adjust(5, 5)
    return builder.as_markup()


def sleep_fall_kb(sleep_id: int, score: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for key, label in (("easy", "Легко"), ("neutral", "Обычно"), ("hard", "Тяжело")):
        builder.button(
            text=label,
            callback_data=SleepCallback(
                action="fall",
                score=score,
                fall=key,
                sleep_id=sleep_id,
            ).pack(),
            style=BTN_STYLE_PRIMARY,
        )
    builder.adjust(1)
    return builder.as_markup()


def sleep_wake_type_kb(sleep_id: int, score: int, fall: str) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for key, label in (("natural", "Сам"), ("alarm", "Будильник")):
        builder.button(
            text=label,
            callback_data=SleepCallback(
                action="wake_type",
                score=score,
                fall=fall,
                wake_type=key,
                sleep_id=sleep_id,
            ).pack(),
            style=BTN_STYLE_PRIMARY,
        )
    builder.adjust(2)
    return builder.as_markup()


def graph_kb(
    *,
    week_offset: int,
    chart: str,
    day_index: int,
    utc_offset_hours: int,
) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for key, label in (("week", "Неделя"), ("day", "День"), ("rhythm", "Стабильность")):
        text = f"· {label} ·" if chart == key else label
        builder.button(
            text=text,
            callback_data=GraphCallback(
                action="chart",
                week_offset=week_offset,
                day_index=day_index,
                chart=key,
            ).pack(),
            style=BTN_STYLE_PRIMARY,
        )

    if chart == "day":
        week_start, _ = local_week_bounds(utc_offset_hours, week_offset)
        for index in range(7):
            day = week_start + timedelta(days=index)
            short = WEEKDAY_SHORT[day.weekday()]
            label = f"· {short} {day.day:02d} ·" if index == day_index else f"{short} {day.day:02d}"
            builder.button(
                text=label,
                callback_data=GraphCallback(
                    action="pick",
                    week_offset=week_offset,
                    day_index=index,
                    chart="day",
                ).pack(),
                style=BTN_STYLE_PRIMARY,
            )

    builder.button(
        text="← Предыдущая неделя",
        callback_data=GraphCallback(
            action="prev",
            week_offset=week_offset,
            day_index=day_index,
            chart=chart,
        ).pack(),
        style=BTN_STYLE_PRIMARY,
    )
    if week_offset < 0:
        builder.button(
            text="Следующая неделя →",
            callback_data=GraphCallback(
                action="next",
                week_offset=week_offset,
                day_index=day_index,
                chart=chart,
            ).pack(),
            style=BTN_STYLE_PRIMARY,
        )
    builder.button(
        text="← Меню",
        callback_data=GraphCallback(
            action="dismiss",
            week_offset=week_offset,
            day_index=day_index,
            chart=chart,
        ).pack(),
        style=BTN_STYLE_PRIMARY,
    )

    if chart == "day":
        if week_offset < 0:
            builder.adjust(3, 7, 2, 1)
        else:
            builder.adjust(3, 7, 1, 1)
    elif week_offset < 0:
        builder.adjust(3, 2, 1)
    else:
        builder.adjust(3, 1, 1)
    return builder.as_markup()
