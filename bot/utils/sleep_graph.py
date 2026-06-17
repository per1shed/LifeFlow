from __future__ import annotations

import io
from datetime import date, datetime, timedelta, time, timezone

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.lines import Line2D
from matplotlib.patches import FancyBboxPatch, Patch

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "axes.unicode_minus": False,
})

from bot.db.models import SleepGoal, SleepLog
from bot.texts import DAY_TIMELINE_GUIDE, GRAPH_RHYTHM_GUIDE, GRAPH_WEEK_GUIDE
from bot.utils.timezone import to_user_local, user_local_now, user_timezone

WEEKDAY_SHORT = ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс")
WEEKDAY_FULL = (
    "Понедельник", "Вторник", "Среда", "Четверг",
    "Пятница", "Суббота", "Воскресенье",
)

_BG = "#FFFFFF"
_GRID = "#E5E5EA"
_TEXT = "#1D1D1F"
_TEXT_MUTED = "#86868B"
_SLEEP = "#5856D6"
_SLEEP_OPEN = "#7D7AFF"
_WEEK_SLEEP = "#5856D6"
_WEEK_SLEEP_BORDER = "#4F46E5"
_WEEK_GOAL_LINE = "#C7C7CC"
_WEEK_GOAL_BAND = "#5856D6"
_WEEK_COLUMN_ALT = "#F2F2F7"
_RHYTHM_BED = "#5856D6"
_RHYTHM_WAKE = "#8E8CF0"
_RHYTHM_STABLE_BAND = "#34C759"
_WEEK_HOURS = 24
_STABLE_MINUTES = 30
_WEEK_WINDOW_START_HOUR = 12
_WEEK_WINDOW_END_HOUR = 39  # 15:00 следующего дня (12 + 27)


def local_week_bounds(utc_offset_hours: int, week_offset: int = 0) -> tuple[date, date]:
    local_today = user_local_now(utc_offset_hours).date()
    reference = local_today + timedelta(weeks=week_offset)
    week_start = reference - timedelta(days=reference.weekday())
    week_end = week_start + timedelta(days=6)
    return week_start, week_end


def local_date_for_day_index(
    utc_offset_hours: int,
    week_offset: int,
    day_index: int,
) -> date:
    week_start, _ = local_week_bounds(utc_offset_hours, week_offset)
    return week_start + timedelta(days=day_index)


def default_day_index(utc_offset_hours: int, week_offset: int = 0) -> int:
    week_start, week_end = local_week_bounds(utc_offset_hours, week_offset)
    local_today = user_local_now(utc_offset_hours).date()
    if week_start <= local_today <= week_end:
        return (local_today - week_start).days
    return 6


def week_graph_caption(week_offset: int, utc_offset_hours: int) -> str:
    week_start, week_end = local_week_bounds(utc_offset_hours, week_offset)
    dates = f"📊 {week_start.strftime('%d.%m')} – {week_end.strftime('%d.%m')}"
    return f"{dates}\n\n{GRAPH_WEEK_GUIDE}"


def day_graph_caption(local_date: date) -> str:
    weekday = WEEKDAY_FULL[local_date.weekday()]
    return f"📅 {weekday}, {local_date.strftime('%d.%m')}\n\n{DAY_TIMELINE_GUIDE}"


def rhythm_graph_caption(week_offset: int, utc_offset_hours: int) -> str:
    week_start, week_end = local_week_bounds(utc_offset_hours, week_offset)
    dates = f"📐 {week_start.strftime('%d.%m')} – {week_end.strftime('%d.%m')}"
    return f"{dates}\n\n{GRAPH_RHYTHM_GUIDE}"


def _clip_to_local_day(
    start: datetime,
    end: datetime,
    local_date: date,
    utc_offset_hours: int,
) -> tuple[float, float] | None:
    tz = user_timezone(utc_offset_hours)
    day_start = datetime.combine(local_date, time.min, tzinfo=tz)
    day_end = day_start + timedelta(days=1)
    clip_start = max(start.astimezone(tz), day_start)
    clip_end = min(end.astimezone(tz), day_end)
    if clip_start >= clip_end:
        return None
    hour_start = (clip_start - day_start).total_seconds() / 3600
    hour_end = (clip_end - day_start).total_seconds() / 3600
    return hour_start, hour_end



def _format_hour_minute(hour_float: float) -> str:
    total_minutes = int(round(hour_float * 60))
    hour = (total_minutes // 60) % 24
    minute = total_minutes % 60
    return f"{hour:02d}:{minute:02d}"


def _day_axis_label(hour: float) -> str:
    hour_int = int(hour) % 24
    if hour_int == 0:
        return "00:00"
    if hour_int == 12:
        return "12:00"
    return f"{hour_int:02d}:00"


def _week_hour_tick_label(hour: float) -> str:
    return _day_axis_label(hour)


def _draw_goal_band(ax, goal: SleepGoal) -> None:
    goal_bed = goal.target_bed_hour + goal.target_bed_minute / 60.0
    goal_wake = goal.target_wake_hour + goal.target_wake_minute / 60.0

    if goal_bed > goal_wake:
        for bottom, top in ((goal_bed, _WEEK_HOURS), (0, goal_wake)):
            ax.axhspan(bottom, top, color=_WEEK_GOAL_BAND, alpha=0.07, zorder=0)
        ax.axhline(goal_bed, color=_WEEK_GOAL_LINE, linestyle=(0, (5, 4)), linewidth=1.1, zorder=1)
        ax.axhline(goal_wake, color=_WEEK_GOAL_LINE, linestyle=(0, (5, 4)), linewidth=1.1, zorder=1)
        ax.text(
            6.72,
            goal_bed,
            f"цель {goal.target_bed_hour:02d}:{goal.target_bed_minute:02d}",
            fontsize=8,
            color=_TEXT_MUTED,
            va="bottom",
            clip_on=True,
        )
        ax.text(
            6.72,
            goal_wake,
            f"цель {goal.target_wake_hour:02d}:{goal.target_wake_minute:02d}",
            fontsize=8,
            color=_TEXT_MUTED,
            va="top",
            clip_on=True,
        )
        return

    ax.axhspan(goal_bed, goal_wake, color=_WEEK_GOAL_BAND, alpha=0.07, zorder=0)
    ax.axhline(goal_bed, color=_WEEK_GOAL_LINE, linestyle=(0, (5, 4)), linewidth=1.1, zorder=1)
    ax.axhline(goal_wake, color=_WEEK_GOAL_LINE, linestyle=(0, (5, 4)), linewidth=1.1, zorder=1)
    ax.text(
        6.72,
        goal_bed,
        f"цель {goal.target_bed_hour:02d}:{goal.target_bed_minute:02d}",
        fontsize=8,
        color=_TEXT_MUTED,
        va="bottom",
        clip_on=True,
    )
    ax.text(
        6.72,
        goal_wake,
        f"цель {goal.target_wake_hour:02d}:{goal.target_wake_minute:02d}",
        fontsize=8,
        color=_TEXT_MUTED,
        va="top",
        clip_on=True,
    )


_DAY_BAR_HEIGHT = 0.36
_DAY_ROW_STEP = 0.78
_DAY_TRACK_BASE = 0.72
_DAY_LABEL_FONT = 9
_DAY_LABEL_MARGIN = 0.35
_WEEK_LABEL_FONT = 11


def _estimate_text_width_hours(text: str, *, fontsize: float = _DAY_LABEL_FONT) -> float:
    return max(0.75, len(text) * 0.14 * (fontsize / 9.0))


def _single_time_width_hours(*, fontsize: float = _DAY_LABEL_FONT) -> float:
    return _estimate_text_width_hours("00:00", fontsize=fontsize)


def _estimate_week_text_width_hours(text: str, *, fontsize: float = _WEEK_LABEL_FONT) -> float:
    # X-axis in weekly chart is measured in hours, so we estimate text width in the same units.
    return max(0.65, len(text) * 0.13 * (fontsize / 11.0))


def _draw_day_segment_labels(
    ax,
    start_h: float,
    end_h: float,
    y: float,
    start_label: str,
    end_label: str,
) -> float:
    width = end_h - start_h
    center = start_h + width / 2
    combined = f"{start_label} — {end_label}"
    combined_w = _estimate_text_width_hours(combined)
    single_w = max(_single_time_width_hours(), _estimate_text_width_hours(start_label))

    label_y_above = y + _DAY_BAR_HEIGHT + 0.08
    label_y_below = y - 0.06
    text_kw = dict(
        fontsize=_DAY_LABEL_FONT,
        color=_WEEK_SLEEP_BORDER,
        fontweight="700",
        zorder=3,
        clip_on=False,
    )

    def _fits(left: float, text_width: float) -> bool:
        return left >= _DAY_LABEL_MARGIN and left + text_width <= 24 - _DAY_LABEL_MARGIN

    fits_centered = _fits(center - combined_w / 2, combined_w)
    if fits_centered:
        ax.text(center, label_y_above, combined, ha="center", va="bottom", **text_kw)
        return 0.42

    start_left_ok = _fits(start_h, single_w)
    end_right_ok = _fits(end_h - single_w, single_w)
    endpoints_separated = start_h + single_w + 0.12 <= end_h - single_w

    if endpoints_separated and start_left_ok and end_right_ok:
        ax.text(start_h, label_y_above, start_label, ha="left", va="bottom", **text_kw)
        ax.text(end_h, label_y_below, end_label, ha="right", va="top", **text_kw)
        return 0.42

    if width >= 2.0 and _fits(center - combined_w / 2, min(combined_w, width * 0.92)):
        ax.text(
            center,
            y + _DAY_BAR_HEIGHT / 2,
            combined,
            ha="center",
            va="center",
            **text_kw,
        )
        return 0.42

    stacked = f"{start_label}\n{end_label}"
    stacked_w = _estimate_text_width_hours(start_label)
    stacked_h = 0.38

    if end_h + 0.12 + stacked_w <= 24 - _DAY_LABEL_MARGIN:
        ax.text(
            end_h + 0.12,
            y + _DAY_BAR_HEIGHT / 2,
            stacked,
            ha="left",
            va="center",
            linespacing=0.9,
            **text_kw,
        )
        return max(0.42, stacked_h + 0.12)

    if start_h - 0.12 - stacked_w >= _DAY_LABEL_MARGIN:
        ax.text(
            start_h - 0.12,
            y + _DAY_BAR_HEIGHT / 2,
            stacked,
            ha="right",
            va="center",
            linespacing=0.9,
            **text_kw,
        )
        return max(0.42, stacked_h + 0.12)

    if start_left_ok or not end_right_ok:
        ax.text(start_h, label_y_above, start_label, ha="left", va="bottom", **text_kw)
        end_ha = "right" if end_right_ok else "left"
        end_x = end_h if end_right_ok else min(end_h, 24 - _DAY_LABEL_MARGIN - single_w)
        ax.text(end_x, label_y_below, end_label, ha=end_ha, va="top", **text_kw)
    else:
        ax.text(end_h, label_y_below, end_label, ha="right", va="top", **text_kw)
        ax.text(max(start_h, _DAY_LABEL_MARGIN), label_y_above, start_label, ha="left", va="bottom", **text_kw)

    return max(0.42, stacked_h + 0.12)


def _style_clean_axes(ax) -> None:
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_visible(False)
    ax.spines["bottom"].set_visible(False)
    ax.tick_params(length=0)


def _draw_empty_state(ax, message: str) -> None:
    ax.text(
        0.5,
        0.5,
        message,
        transform=ax.transAxes,
        ha="center",
        va="center",
        fontsize=13,
        color=_TEXT_MUTED,
        linespacing=1.6,
    )


def _week_day_labels(days: list[date]) -> list[str]:
    return [f"{WEEKDAY_SHORT[day.weekday()]}\n{day.strftime('%d.%m')}" for day in days]


def _week_span_labels(days: list[date]) -> list[str]:
    labels: list[str] = []
    for day in days:
        next_day = day + timedelta(days=1)
        labels.append(
            f"{WEEKDAY_SHORT[day.weekday()]}–{WEEKDAY_SHORT[next_day.weekday()]}\n"
            f"{day.strftime('%d.%m')}–{next_day.strftime('%d.%m')}"
        )
    return labels


def _add_sleep_capsule(
    ax,
    index: float,
    bottom_y: float,
    top_y: float,
    *,
    start_label: str,
    end_label: str,
) -> None:
    width = 0.38
    height = top_y - bottom_y
    if height <= 0:
        return

    capsule = FancyBboxPatch(
        (index - width / 2, bottom_y),
        width,
        height,
        boxstyle="round,pad=0,rounding_size=0.35",
        linewidth=0,
        facecolor=_WEEK_SLEEP,
        alpha=0.28,
        zorder=2,
    )
    ax.add_patch(capsule)

    outline = FancyBboxPatch(
        (index - width / 2, bottom_y),
        width,
        height,
        boxstyle="round,pad=0,rounding_size=0.35",
        linewidth=1.4,
        edgecolor=_WEEK_SLEEP_BORDER,
        facecolor="none",
        alpha=0.65,
        zorder=3,
    )
    ax.add_patch(outline)

    label_x = index + width / 2 + 0.24
    if height < 2.0:
        ax.text(
            label_x,
            (bottom_y + top_y) / 2,
            f"{start_label}\n{end_label}",
            ha="left",
            va="center",
            fontsize=7.5,
            color=_WEEK_SLEEP_BORDER,
            fontweight="700",
            zorder=5,
            clip_on=True,
        )
        return

    for y, label, text_y_offset, valign in (
        (bottom_y, start_label, 0.2, "bottom"),
        (top_y, end_label, 0.42, "bottom"),
    ):
        ax.text(
            index,
            y + text_y_offset,
            label,
            ha="center",
            va=valign,
            fontsize=7.5,
            color=_WEEK_SLEEP_BORDER,
            fontweight="700",
            zorder=5,
            clip_on=True,
        )


def _clip_to_week_window(
    start: datetime,
    end: datetime,
    local_day: date,
    utc_offset_hours: int,
) -> tuple[datetime, datetime] | None:
    tz = user_timezone(utc_offset_hours)
    window_start = datetime.combine(local_day, time(hour=_WEEK_WINDOW_START_HOUR), tzinfo=tz)
    window_end = window_start + timedelta(hours=_WEEK_WINDOW_END_HOUR - _WEEK_WINDOW_START_HOUR)
    clip_start = max(start.astimezone(tz), window_start)
    clip_end = min(end.astimezone(tz), window_end)
    if clip_start >= clip_end:
        return None
    return clip_start, clip_end


def _week_hours_from_start(
    dt_start: datetime,
    dt_end: datetime,
    local_day: date,
    utc_offset_hours: int,
) -> tuple[float, float]:
    tz = user_timezone(utc_offset_hours)
    window_start = datetime.combine(local_day, time(hour=_WEEK_WINDOW_START_HOUR), tzinfo=tz)
    start_h = _WEEK_WINDOW_START_HOUR + (dt_start - window_start).total_seconds() / 3600
    end_h = _WEEK_WINDOW_START_HOUR + (dt_end - window_start).total_seconds() / 3600
    return float(start_h), float(end_h)


def _add_horizontal_sleep_capsule(
    ax,
    row_y: float,
    start_x: float,
    end_x: float,
    *,
    start_label: str,
    end_label: str,
) -> None:
    width = end_x - start_x
    if width <= 0:
        return

    bar_h = 0.74
    capsule = FancyBboxPatch(
        (start_x, row_y - bar_h / 2),
        width,
        bar_h,
        boxstyle="round,pad=0,rounding_size=0.36",
        linewidth=1.5,
        edgecolor=_WEEK_SLEEP_BORDER,
        facecolor=_WEEK_SLEEP,
        alpha=0.32,
        zorder=3,
    )
    ax.add_patch(capsule)

    duration_h = width
    duration_text = f"{int(duration_h):d}ч {int(round((duration_h % 1) * 60)):02d}м"
    center_x = start_x + width / 2
    duration_font = 18
    time_font = _WEEK_LABEL_FONT
    inside_padding_h = 0.35
    gap_h = 0.18
    x_min = _WEEK_WINDOW_START_HOUR + 0.05
    x_max = _WEEK_WINDOW_END_HOUR - 0.05

    duration_w = _estimate_week_text_width_hours(duration_text, fontsize=duration_font)
    start_w = _estimate_week_text_width_hours(start_label, fontsize=time_font)
    end_w = _estimate_week_text_width_hours(end_label, fontsize=time_font)
    full_inside_need = start_w + end_w + duration_w + 2 * gap_h + 2 * inside_padding_h
    fits_all_inside = full_inside_need <= width

    ax.text(
        center_x,
        row_y,
        duration_text,
        ha="center",
        va="center",
        fontsize=duration_font,
        color=_TEXT,
        zorder=4,
    )

    if fits_all_inside:
        ax.text(
            start_x + inside_padding_h,
            row_y,
            start_label,
            ha="left",
            va="center",
            fontsize=time_font,
            color=_TEXT,
            zorder=4,
        )
        ax.text(
            end_x - inside_padding_h,
            row_y,
            end_label,
            ha="right",
            va="center",
            fontsize=time_font,
            color=_TEXT,
            zorder=4,
        )
        return

    # If labels do not fit in the capsule without overlap:
    # keep only duration inside and move start/end outside.
    start_out_x = max(x_min, start_x - 0.12)
    end_out_x = min(x_max, end_x + 0.12)
    ax.text(
        start_out_x,
        row_y,
        start_label,
        ha="right",
        va="center",
        fontsize=time_font,
        color=_TEXT,
        zorder=4,
        clip_on=False,
    )
    ax.text(
        end_out_x,
        row_y,
        end_label,
        ha="left",
        va="center",
        fontsize=time_font,
        color=_TEXT,
        zorder=4,
        clip_on=False,
    )


def _add_goal_outline(ax, row_y: float, start_x: float, end_x: float) -> None:
    width = end_x - start_x
    if width <= 0:
        return
    outline = FancyBboxPatch(
        (start_x, row_y - 0.4),
        width,
        0.8,
        boxstyle="round,pad=0,rounding_size=0.24",
        linewidth=1.6,
        edgecolor="#C7C7CC",
        facecolor="none",
        alpha=0.9,
        zorder=2,
    )
    ax.add_patch(outline)


def _goal_window_for_row(day: date, goal: SleepGoal, utc_offset_hours: int) -> tuple[float, float]:
    tz = user_timezone(utc_offset_hours)
    goal_start = datetime.combine(
        day,
        time(hour=goal.target_bed_hour, minute=goal.target_bed_minute),
        tzinfo=tz,
    )
    if goal.target_bed_hour < _WEEK_WINDOW_START_HOUR:
        goal_start += timedelta(days=1)

    goal_end = datetime.combine(
        day,
        time(hour=goal.target_wake_hour, minute=goal.target_wake_minute),
        tzinfo=tz,
    )
    if goal.target_wake_hour < _WEEK_WINDOW_START_HOUR or goal_end <= goal_start:
        goal_end += timedelta(days=1)

    return _week_hours_from_start(goal_start, goal_end, day, utc_offset_hours)


def _target_sleep_interval(goal: SleepGoal) -> tuple[float, float]:
    bed_min = goal.target_bed_hour * 60 + goal.target_bed_minute
    wake_min = goal.target_wake_hour * 60 + goal.target_wake_minute
    start_x = _to_extended_hour(bed_min, pivot_hour=_WEEK_WINDOW_START_HOUR)
    end_x = _to_extended_hour(wake_min, pivot_hour=_WEEK_WINDOW_START_HOUR)
    if end_x <= start_x:
        end_x += 24.0
    return start_x, end_x


def _move_toward(current: float, target: float, max_step_hours: float = 0.5) -> float:
    diff = target - current
    if abs(diff) <= max_step_hours:
        return target
    return current + max_step_hours if diff > 0 else current - max_step_hours


def _correction_window_by_day(
    days: list[date],
    day_segments: dict[int, list[tuple[float, float, str, str]]],
    goal: SleepGoal,
) -> dict[int, tuple[float, float]]:
    target_start, target_end = _target_sleep_interval(goal)
    target_duration = target_end - target_start
    correction: dict[int, tuple[float, float]] = {}
    planned_start = target_start

    for idx, _ in enumerate(days):
        row_segments = day_segments[idx]
        if row_segments:
            # Use the main (longest) actual sleep block as current baseline.
            main_start, main_end, _, _ = max(
                row_segments,
                key=lambda seg: seg[1] - seg[0],
            )
            baseline_start = main_start
            if idx in correction:
                baseline_start = correction[idx][0]
            planned_start = _move_toward(baseline_start, target_start, max_step_hours=0.5)
        else:
            planned_start = _move_toward(planned_start, target_start, max_step_hours=0.5)

        planned_end = planned_start + target_duration
        correction[idx] = (planned_start, planned_end)

    return correction


def render_week_sleep_graph(
    sleeps: list[SleepLog],
    utc_offset_hours: int,
    week_offset: int = 0,
    goal: SleepGoal | None = None,
) -> io.BytesIO:
    week_start, week_end = local_week_bounds(utc_offset_hours, week_offset)
    days = [week_start + timedelta(days=i) for i in range(7)]
    day_segments: dict[int, list[tuple[float, float, str, str]]] = {index: [] for index in range(7)}

    for sleep in sleeps:
        if sleep.wake is None:
            continue
        for index, day in enumerate(days):
            segment = _clip_to_week_window(sleep.bed, sleep.wake, day, utc_offset_hours)
            if segment is None:
                continue
            clip_start, clip_end = segment
            start_h, end_h = _week_hours_from_start(clip_start, clip_end, day, utc_offset_hours)
            day_segments[index].append((
                start_h,
                end_h,
                clip_start.strftime("%H:%M"),
                clip_end.strftime("%H:%M"),
            ))

    has_data = any(day_segments[index] for index in range(7))

    fig, ax = plt.subplots(figsize=(15.6, 8.2), facecolor=_BG)
    ax.set_facecolor(_BG)

    for index in range(7):
        if index % 2 == 0:
            ax.axhspan(index - 0.5, index + 0.5, color=_WEEK_COLUMN_ALT, alpha=0.55, zorder=0)

    target_start_x = target_end_x = None
    correction_windows: dict[int, tuple[float, float]] = {}
    if goal is not None:
        target_start_x, target_end_x = _target_sleep_interval(goal)
        ax.axvspan(target_start_x, target_end_x, color="#DCDCE2", alpha=0.24, zorder=0)
        ax.axvline(target_start_x, color=_WEEK_GOAL_LINE, linestyle=(0, (5, 4)), linewidth=1.2, zorder=1)
        ax.axvline(target_end_x, color=_WEEK_GOAL_LINE, linestyle=(0, (5, 4)), linewidth=1.2, zorder=1)
        correction_windows = _correction_window_by_day(days, day_segments, goal)

    if has_data:
        for index in range(7):
            row_y = index
            if goal is not None and index in correction_windows:
                corr_start, corr_end = correction_windows[index]
                _add_goal_outline(ax, row_y, corr_start, corr_end)
            for start_h, end_h, start_label, end_label in day_segments[index]:
                _add_horizontal_sleep_capsule(
                    ax,
                    row_y,
                    start_h,
                    end_h,
                    start_label=start_label,
                    end_label=end_label,
                )
    else:
        _draw_empty_state(ax, "Нет записей за эту неделю\nОтмечайте «Лёг» и «Проснулся»")

    hour_ticks = list(range(_WEEK_WINDOW_START_HOUR, _WEEK_WINDOW_END_HOUR + 1, 3))
    hour_labels = [f"{(hour % 24):02d}:00" for hour in hour_ticks]
    ax.set_xticks(hour_ticks)
    ax.set_xticklabels(hour_labels, color=_TEXT, fontsize=10)
    ax.xaxis.tick_top()
    ax.tick_params(axis="x", pad=6)
    ax.set_xlim(_WEEK_WINDOW_START_HOUR - 0.1, _WEEK_WINDOW_END_HOUR + 0.35)
    ax.set_ylim(-1.2, 6.6)
    ax.invert_yaxis()
    ax.set_yticks(range(7))
    ax.set_yticklabels(_week_span_labels(days), color=_TEXT, fontsize=10)
    ax.set_title(
        f"Режим сна · {week_start.strftime('%d.%m')} – {week_end.strftime('%d.%m')}",
        color=_TEXT,
        fontsize=15,
        fontweight="700",
        pad=24,
    )
    midnight_x = _WEEK_WINDOW_START_HOUR + 12
    ax.axvline(midnight_x, color="#D1D1D6", linewidth=1.1, linestyle=(0, (3, 3)), zorder=1)
    ax.text(
        midnight_x - 0.25,
        -0.8,
        "предыдущий день",
        ha="right",
        va="center",
        fontsize=9,
        color=_TEXT_MUTED,
        zorder=5,
    )
    ax.text(
        _WEEK_WINDOW_START_HOUR + 12.25,
        -0.8,
        "следующий день",
        ha="left",
        va="center",
        fontsize=9,
        color=_TEXT_MUTED,
    )
    ax.text(
        0.5,
        1.1,
        "Горизонтальная шкала: 12:00 → 15:00 следующего дня",
        transform=ax.transAxes,
        ha="center",
        fontsize=9,
        color=_TEXT_MUTED,
    )
    if target_start_x is not None and target_end_x is not None and goal is not None:
        ax.text(
            target_end_x,
            -1.03,
            f"Целевой интервал: {goal.target_bed_hour:02d}:{goal.target_bed_minute:02d}"
            f"–{goal.target_wake_hour:02d}:{goal.target_wake_minute:02d}",
            ha="right",
            va="center",
            fontsize=9,
            color=_TEXT_MUTED,
        )
    ax.set_ylabel("Пары дней", color=_TEXT_MUTED, fontsize=11)
    _style_clean_axes(ax)
    ax.tick_params(axis="y", colors=_TEXT_MUTED, labelsize=10, pad=8)
    ax.grid(True, axis="x", color=_GRID, linewidth=0.8, alpha=0.9)
    ax.set_axisbelow(True)
    ax.legend(
        handles=[
            Patch(facecolor=_WEEK_SLEEP, edgecolor=_WEEK_SLEEP_BORDER, alpha=0.35, label="Ваш сон"),
            Line2D([0], [0], color=_WEEK_GOAL_LINE, linestyle=(0, (5, 4)), linewidth=1.7, label="Целевой интервал"),
            Line2D([0], [0], color="#C7C7CC", linewidth=1.7, label="План коррекции"),
        ],
        loc="lower right",
        bbox_to_anchor=(1.0, -0.1),
        ncol=3,
        frameon=False,
        fontsize=9,
    )
    fig.tight_layout()
    fig.subplots_adjust(left=0.12, right=0.995, bottom=0.12, top=0.85)

    buffer = io.BytesIO()
    fig.savefig(buffer, format="png", dpi=150, facecolor=_BG)
    plt.close(fig)
    buffer.seek(0)
    return buffer


def render_day_timeline(
    sleeps: list[SleepLog],
    local_date: date,
    utc_offset_hours: int,
) -> io.BytesIO:
    weekday = WEEKDAY_SHORT[local_date.weekday()]
    segments: list[tuple[float, float, bool, str, str]] = []

    for sleep in sleeps:
        end = sleep.wake or datetime.now(timezone.utc)
        segment = _clip_to_local_day(sleep.bed, end, local_date, utc_offset_hours)
        if segment is None:
            continue
        start_h, end_h = segment
        segments.append((
            start_h,
            end_h,
            sleep.is_open,
            _format_hour_minute(start_h),
            _format_hour_minute(end_h),
        ))

    fig, ax = plt.subplots(figsize=(10, 4.2), facecolor=_BG)
    ax.set_facecolor(_BG)

    ax.axvspan(22, 24, color="#ECEAFB", zorder=0)
    ax.axvspan(0, 7, color="#ECEAFB", zorder=0)

    if segments:
        extra_top = 0.42
        for index, (start_h, end_h, is_open, start_label, end_label) in enumerate(segments):
            y = _DAY_TRACK_BASE + index * _DAY_ROW_STEP
            width = end_h - start_h
            patch = FancyBboxPatch(
                (start_h, y),
                width,
                _DAY_BAR_HEIGHT,
                boxstyle="round,pad=0,rounding_size=0.25",
                linewidth=1.2,
                edgecolor=_WEEK_SLEEP_BORDER,
                facecolor=_SLEEP_OPEN if is_open else _SLEEP,
                alpha=0.35 if is_open else 0.28,
                zorder=2,
            )
            ax.add_patch(patch)
            extra_top = max(
                extra_top,
                _draw_day_segment_labels(ax, start_h, end_h, y, start_label, end_label),
            )
        top = _DAY_TRACK_BASE + (len(segments) - 1) * _DAY_ROW_STEP + _DAY_BAR_HEIGHT + extra_top
        ax.set_ylim(0, max(1.55, top))
    else:
        _draw_empty_state(ax, "В этот день сна нет\nВыберите другой день или отметьте сон")
        ax.set_ylim(0, 1.45)

    ax.set_xlim(0, 24)
    ax.set_xticks([0, 6, 12, 18, 24])
    ax.set_xticklabels([_day_axis_label(h) for h in (0, 6, 12, 18, 24)], color=_TEXT_MUTED, fontsize=9)
    ax.set_yticks([])
    ax.set_xlabel("Локальное время", color=_TEXT_MUTED, fontsize=11, labelpad=14)
    ax.set_title(
        f"{weekday}, {local_date.strftime('%d.%m.%Y')}",
        color=_TEXT,
        fontsize=15,
        fontweight="700",
        pad=14,
    )
    ax.text(
        0.0,
        1.03,
        "Фиолетовая полоска — когда вы спали в этот календарный день",
        transform=ax.transAxes,
        ha="left",
        fontsize=9,
        color=_TEXT_MUTED,
    )
    _style_clean_axes(ax)
    ax.grid(True, axis="x", color=_GRID, linewidth=0.7, alpha=0.85)
    ax.set_axisbelow(True)
    legend_handles = [
        Patch(facecolor=_SLEEP, edgecolor=_WEEK_SLEEP_BORDER, alpha=0.35, label="Сон"),
    ]
    if any(is_open for _, _, is_open, _, _ in segments):
        legend_handles.append(
            Patch(facecolor=_SLEEP_OPEN, edgecolor=_WEEK_SLEEP_BORDER, alpha=0.35, label="Сейчас спите"),
        )
    ax.legend(
        handles=legend_handles,
        loc="upper right",
        frameon=True,
        fancybox=True,
        framealpha=0.94,
        edgecolor=_GRID,
        fontsize=9,
    )
    fig.tight_layout()
    fig.subplots_adjust(bottom=0.16, top=0.86)

    buffer = io.BytesIO()
    fig.savefig(buffer, format="png", dpi=150, facecolor=_BG)
    plt.close(fig)
    buffer.seek(0)
    return buffer


def _circular_diff_minutes(actual: int, target: int) -> int:
    diff = actual - target
    if diff > 12 * 60:
        diff -= 24 * 60
    if diff < -12 * 60:
        diff += 24 * 60
    return diff


def _to_extended_hour(total_minutes: int, *, pivot_hour: int = 21) -> float:
    hour = (total_minutes % (24 * 60)) / 60.0
    if hour < pivot_hour:
        hour += 24.0
    return hour


def _score_ease_per_day(
    sleeps: list[SleepLog],
    week_start: date,
    week_end: date,
    utc_offset_hours: int,
) -> tuple[list[float], list[float]]:
    latest_by_day: dict[date, SleepLog] = {}
    tz = user_timezone(utc_offset_hours)
    week_start_dt = datetime.combine(week_start, time.min, tzinfo=tz)
    week_end_dt = datetime.combine(week_end + timedelta(days=1), time.min, tzinfo=tz)
    for sleep in sleeps:
        if sleep.wake is None:
            continue
        bed_local = sleep.bed.astimezone(tz)
        local_wake = to_user_local(sleep.wake, utc_offset_hours)
        # Include any sleep overlapping current week window, even if wake spills to next week day.
        if bed_local >= week_end_dt or local_wake <= week_start_dt:
            continue
        wake_day = local_wake.date()
        if wake_day < week_start:
            wake_day = week_start
        elif wake_day > week_end:
            wake_day = week_end
        existing = latest_by_day.get(wake_day)
        if existing is None or (existing.wake is not None and sleep.wake > existing.wake):
            latest_by_day[wake_day] = sleep

    ease_map = {"easy": 9.0, "neutral": 6.0, "hard": 3.0}
    score_values: list[float] = []
    ease_values: list[float] = []
    for i in range(7):
        day = week_start + timedelta(days=i)
        record = latest_by_day.get(day)
        score_values.append(float(record.score) if record and record.score is not None else 0.0)
        ease_values.append(ease_map.get(record.fall_asleep or "", 0.0) if record else 0.0)
    return score_values, ease_values


def _density_curve(values: list[float], x: np.ndarray, sigma: float = 0.9) -> np.ndarray:
    if not values:
        return np.zeros_like(x)
    y = np.zeros_like(x)
    for value in values:
        y += np.exp(-0.5 * ((x - value) / sigma) ** 2)
    max_y = float(y.max())
    if max_y <= 1e-9:
        return np.zeros_like(x)
    return y / max_y


def render_rhythm_stability_graph(
    sleeps: list[SleepLog],
    goal: SleepGoal,
    utc_offset_hours: int,
    week_offset: int = 0,
) -> io.BytesIO:
    week_start, week_end = local_week_bounds(utc_offset_hours, week_offset)
    days = [week_start + timedelta(days=i) for i in range(7)]
    score_values, ease_values = _score_ease_per_day(sleeps, week_start, week_end, utc_offset_hours)

    bed_values: list[float] = []
    wake_values: list[float] = []
    natural_scores: list[float] = []
    alarm_scores: list[float] = []
    tz = user_timezone(utc_offset_hours)
    week_start_dt = datetime.combine(week_start, time.min, tzinfo=tz)
    week_end_dt = datetime.combine(week_end + timedelta(days=1), time.min, tzinfo=tz)
    for sleep in sleeps:
        if sleep.wake is None:
            continue
        bed_local = sleep.bed.astimezone(tz)
        wake_local = to_user_local(sleep.wake, utc_offset_hours)
        if bed_local >= week_end_dt or wake_local <= week_start_dt:
            continue
        bed_minutes = bed_local.hour * 60 + bed_local.minute
        wake_minutes = wake_local.hour * 60 + wake_local.minute
        bed_values.append(_to_extended_hour(bed_minutes))
        wake_values.append(_to_extended_hour(wake_minutes))
        if sleep.score is not None:
            if sleep.wake_type == "natural":
                natural_scores.append(float(sleep.score))
            elif sleep.wake_type == "alarm":
                alarm_scores.append(float(sleep.score))

    fig, (ax_top, ax_mid, ax_bottom) = plt.subplots(
        3,
        1,
        figsize=(11.4, 8.4),
        facecolor=_BG,
        gridspec_kw={"height_ratios": [1.3, 1.5, 1.4], "hspace": 0.36},
    )
    for ax in (ax_top, ax_mid, ax_bottom):
        ax.set_facecolor(_BG)

    # 1) Качество и простота засыпания
    y = np.arange(7)
    ax_top.barh(y, ease_values, color="#F4C430", alpha=0.85, edgecolor="#E0B31B", height=0.72, zorder=1)
    ax_top.barh(y, score_values, color=_RHYTHM_BED, alpha=0.72, edgecolor=_WEEK_SLEEP_BORDER, height=0.58, zorder=2)
    for idx, (score, ease) in enumerate(zip(score_values, ease_values)):
        if score > 0:
            ax_top.text(score - 0.12, idx, f"{int(score)}", ha="right", va="center", fontsize=10, color="white", zorder=3)
        if ease > 0:
            ax_top.text(ease + 0.12, idx, f"{int(ease)}", ha="left", va="center", fontsize=10, color=_TEXT, zorder=3)
    ax_top.set_yticks(y)
    ax_top.set_yticklabels([WEEKDAY_SHORT[d.weekday()] for d in days], fontsize=10, color=_TEXT)
    ax_top.invert_yaxis()
    ax_top.set_xlim(0, 10.8)
    ax_top.set_xticks(range(1, 11))
    ax_top.set_xticklabels([])
    ax_top.grid(True, axis="x", color=_GRID, linewidth=0.7, alpha=0.85)
    ax_top.set_title("Качество и простота засыпания (1–10)", loc="left", fontsize=12, color=_TEXT, pad=2, fontweight="700")
    ax_top.text(10.8, -0.5, "Простота засыпания", ha="right", va="center", fontsize=9, color=_TEXT_MUTED)
    ax_top.set_ylabel("Качество\nи простота\nзасыпания", color=_TEXT, fontsize=10)
    _style_clean_axes(ax_top)

    # 2) Стабилизация режима vs цель (области)
    x = np.linspace(21, 33, 360)
    bed_density = _density_curve(bed_values, x, sigma=0.85)
    wake_density = _density_curve(wake_values, x, sigma=0.95)
    ax_mid.fill_between(x, 0, wake_density, color="#B7B7BD", alpha=0.35, zorder=1)
    ax_mid.fill_between(x, 0, bed_density, color=_RHYTHM_BED, alpha=0.28, zorder=2)
    ax_mid.plot(x, wake_density, color="#A8A8AE", linewidth=1.2, alpha=0.65, zorder=3)
    ax_mid.plot(x, bed_density, color=_WEEK_SLEEP_BORDER, linewidth=1.2, alpha=0.65, zorder=4)

    goal_bed = _to_extended_hour(goal.target_bed_hour * 60 + goal.target_bed_minute)
    goal_wake = _to_extended_hour(goal.target_wake_hour * 60 + goal.target_wake_minute)
    if goal_wake <= goal_bed:
        goal_wake += 24
    ax_mid.axvspan(goal_bed, goal_wake, color="#DCDCE2", alpha=0.35, zorder=0)
    ax_mid.axhline(0.88, color="#6C6C70", linestyle=(0, (5, 4)), linewidth=1.1, zorder=5)
    ax_mid.text(
        32.9,
        0.92,
        f"Целевой интервал ({goal.target_bed_hour:02d}:{goal.target_bed_minute:02d}–"
        f"{goal.target_wake_hour:02d}:{goal.target_wake_minute:02d})",
        ha="right",
        va="bottom",
        fontsize=9,
        color=_TEXT,
    )
    ax_mid.set_xlim(21, 33)
    ax_mid.set_ylim(0, 1.1)
    ax_mid.set_yticks([])
    ax_mid.set_xticks([21, 23, 24, 27, 31, 33])
    ax_mid.set_xticklabels(["21:00", "23:00", "00:00", "03:00", "07:00", "09:00"], color=_TEXT, fontsize=10)
    ax_mid.grid(True, axis="x", color=_GRID, linewidth=0.7, alpha=0.85)
    ax_mid.set_title("Стабилизация режима vs. Цель", loc="left", fontsize=12, color=_TEXT, pad=8, fontweight="700")
    ax_mid.set_ylabel("Стабильность\nрежима цель", color=_TEXT, fontsize=10)
    _style_clean_axes(ax_mid)

    # 3) Сравнение по типу пробуждения
    groups = [("Самостоятельно", natural_scores), ("Будильник", alarm_scores)]
    positions = np.arange(len(groups))
    avg_vals = [round(sum(vals) / len(vals), 1) if vals else 0.0 for _, vals in groups]
    colors = [_RHYTHM_BED, "#F4C430"]
    ax_bottom.bar(
        positions,
        avg_vals,
        width=0.48,
        color=colors,
        edgecolor=[_WEEK_SLEEP_BORDER, "#D9AE20"],
        alpha=0.75,
        zorder=2,
    )
    rng = np.random.default_rng(7)
    for idx, (_, vals) in enumerate(groups):
        if not vals:
            continue
        jitter = rng.normal(0, 0.045, size=len(vals))
        ax_bottom.scatter(
            np.full(len(vals), positions[idx]) + jitter,
            vals,
            s=34,
            color="#FFFFFF",
            edgecolors=_WEEK_SLEEP_BORDER if idx == 0 else "#D9AE20",
            linewidths=1.0,
            zorder=3,
            alpha=0.9,
        )
        ax_bottom.text(
            positions[idx],
            min(10.3, avg_vals[idx] + 0.45),
            f"{avg_vals[idx]:.1f} · n={len(vals)}",
            ha="center",
            va="bottom",
            fontsize=9,
            color=_TEXT,
        )
    ax_bottom.set_xlim(-0.4, len(groups) - 0.6 + 0.8)
    ax_bottom.set_ylim(1, 10)
    ax_bottom.set_xticks(positions)
    ax_bottom.set_xticklabels([label for label, _ in groups], fontsize=11, color=_TEXT)
    ax_bottom.set_yticks(range(1, 11))
    ax_bottom.set_yticklabels([str(i) for i in range(1, 11)], fontsize=10, color=_TEXT_MUTED)
    ax_bottom.grid(True, axis="y", color=_GRID, linewidth=0.7, alpha=0.85)
    ax_bottom.set_title("Сравнение по типу пробуждения", loc="left", fontsize=12, color=_TEXT, pad=8, fontweight="700")
    ax_bottom.set_ylabel("Оценка", color=_TEXT, fontsize=10)
    _style_clean_axes(ax_bottom)

    fig.suptitle(
        f"Качество сна · {week_start.strftime('%d.%m')} – {week_end.strftime('%d.%m')}",
        color=_TEXT,
        fontsize=15,
        fontweight="700",
        y=0.99,
    )
    fig.tight_layout()
    fig.subplots_adjust(top=0.92)

    buffer = io.BytesIO()
    fig.savefig(buffer, format="png", dpi=150, facecolor=_BG)
    plt.close(fig)
    buffer.seek(0)
    return buffer
