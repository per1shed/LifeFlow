from __future__ import annotations

import io
from datetime import date, datetime, timedelta, time, timezone

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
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


def _estimate_text_width_hours(text: str, *, fontsize: float = _DAY_LABEL_FONT) -> float:
    return max(0.75, len(text) * 0.14 * (fontsize / 9.0))


def _single_time_width_hours(*, fontsize: float = _DAY_LABEL_FONT) -> float:
    return _estimate_text_width_hours("00:00", fontsize=fontsize)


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
        fontweight="600",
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
            fontweight="600",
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
            fontweight="600",
            zorder=5,
            clip_on=True,
        )


def render_week_sleep_graph(
    sleeps: list[SleepLog],
    utc_offset_hours: int,
    week_offset: int = 0,
    goal: SleepGoal | None = None,
) -> io.BytesIO:
    week_start, week_end = local_week_bounds(utc_offset_hours, week_offset)
    days = [week_start + timedelta(days=i) for i in range(7)]
    day_segments: dict[int, list[tuple[float, float]]] = {index: [] for index in range(7)}

    for sleep in sleeps:
        if sleep.wake is None:
            continue
        for index, day in enumerate(days):
            segment = _clip_to_local_day(sleep.bed, sleep.wake, day, utc_offset_hours)
            if segment is None:
                continue
            day_segments[index].append(segment)

    has_data = any(day_segments[index] for index in range(7))

    fig, ax = plt.subplots(figsize=(10, 8.2), facecolor=_BG)
    ax.set_facecolor(_BG)

    ax.axhspan(22, _WEEK_HOURS, color="#ECEAFB", zorder=0)
    ax.axhspan(0, 7, color="#ECEAFB", zorder=0)

    for index in range(7):
        if index % 2 == 0:
            ax.axvspan(index - 0.5, index + 0.5, color=_WEEK_COLUMN_ALT, zorder=0)

    if goal is not None:
        _draw_goal_band(ax, goal)

    if has_data:
        for index in range(7):
            for start_h, end_h in day_segments[index]:
                _add_sleep_capsule(
                    ax,
                    index,
                    start_h,
                    end_h,
                    start_label=_format_hour_minute(start_h),
                    end_label=_format_hour_minute(end_h),
                )
    else:
        _draw_empty_state(ax, "Нет записей за эту неделю\nОтмечайте «Лёг» и «Проснулся»")

    ax.set_xticks(range(7))
    ax.set_xticklabels(_week_day_labels(days), color=_TEXT, fontsize=10)
    ax.set_xlim(-0.6, 6.95)
    ax.set_ylim(-0.8, _WEEK_HOURS + 0.8)
    hour_ticks = [0, 6, 12, 18, 24]
    ax.set_yticks(hour_ticks)
    ax.set_yticklabels(
        [_week_hour_tick_label(h) for h in hour_ticks],
        color=_TEXT_MUTED,
        fontsize=10,
    )
    ax.set_title(
        f"Режим сна · {week_start.strftime('%d.%m')} – {week_end.strftime('%d.%m')}",
        color=_TEXT,
        fontsize=15,
        fontweight="600",
        pad=16,
    )
    ax.text(
        0.0,
        1.02,
        "Снизу — 00:00 · сверху — 24:00 · блоки по локальному календарному дню",
        transform=ax.transAxes,
        ha="left",
        fontsize=9,
        color=_TEXT_MUTED,
    )
    ax.set_ylabel("Локальное время", color=_TEXT_MUTED, fontsize=11)
    _style_clean_axes(ax)
    ax.tick_params(axis="y", colors=_TEXT_MUTED, labelsize=10)
    ax.grid(True, axis="y", color=_GRID, linewidth=0.7, alpha=0.85)
    ax.set_axisbelow(True)
    ax.legend(
        handles=[
            Patch(facecolor=_WEEK_SLEEP, edgecolor=_WEEK_SLEEP_BORDER, alpha=0.35, label="Ваш сон"),
            Line2D([0], [0], color=_WEEK_GOAL_LINE, linestyle=(0, (5, 4)), linewidth=1.5, label="Цель"),
        ],
        loc="upper center",
        bbox_to_anchor=(0.5, -0.06),
        ncol=2,
        frameon=False,
        fontsize=10,
    )
    fig.tight_layout()
    fig.subplots_adjust(bottom=0.14, top=0.90)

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
        fontweight="600",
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


def render_rhythm_stability_graph(
    sleeps: list[SleepLog],
    goal: SleepGoal,
    utc_offset_hours: int,
    week_offset: int = 0,
) -> io.BytesIO:
    week_start, week_end = local_week_bounds(utc_offset_hours, week_offset)
    days = [week_start + timedelta(days=i) for i in range(7)]
    bed_target = goal.target_bed_hour * 60 + goal.target_bed_minute
    wake_target = goal.target_wake_hour * 60 + goal.target_wake_minute

    bed_dev = [0.0] * 7
    wake_dev = [0.0] * 7

    for sleep in sleeps:
        if sleep.wake is None:
            continue
        wake_day = to_user_local(sleep.wake, utc_offset_hours).date()
        if wake_day < week_start or wake_day > week_end:
            continue
        idx = (wake_day - week_start).days
        bed_local = to_user_local(sleep.bed, utc_offset_hours)
        wake_local = to_user_local(sleep.wake, utc_offset_hours)
        bed_dev[idx] = abs(_circular_diff_minutes(bed_local.hour * 60 + bed_local.minute, bed_target))
        wake_dev[idx] = abs(_circular_diff_minutes(wake_local.hour * 60 + wake_local.minute, wake_target))

    has_data = any(bed_dev) or any(wake_dev)
    max_dev = max([*bed_dev, *wake_dev, _STABLE_MINUTES + 1])

    fig, ax = plt.subplots(figsize=(10, 5.4), facecolor=_BG)
    ax.set_facecolor(_BG)

    for index in range(7):
        if index % 2 == 0:
            ax.axvspan(index - 0.5, index + 0.5, color=_WEEK_COLUMN_ALT, zorder=0)

    ax.axhspan(
        0,
        _STABLE_MINUTES,
        color=_RHYTHM_STABLE_BAND,
        alpha=0.08,
        zorder=0,
    )
    ax.axhline(_STABLE_MINUTES, color=_RHYTHM_STABLE_BAND, linestyle=(0, (4, 4)), linewidth=1, alpha=0.45, zorder=1)
    ax.text(
        6.75,
        _STABLE_MINUTES,
        f"стабильно до {_STABLE_MINUTES} мин",
        fontsize=8,
        color=_TEXT_MUTED,
        va="bottom",
        ha="right",
        clip_on=True,
    )

    width = 0.34
    x = list(range(7))
    if has_data:
        ax.bar(
            [i - width / 2 for i in x],
            bed_dev,
            width=width,
            color=_RHYTHM_BED,
            alpha=0.55,
            edgecolor=_RHYTHM_BED,
            linewidth=0.8,
            label="Отбой",
            zorder=2,
        )
        ax.bar(
            [i + width / 2 for i in x],
            wake_dev,
            width=width,
            color=_RHYTHM_WAKE,
            alpha=0.75,
            edgecolor=_RHYTHM_WAKE,
            linewidth=0.8,
            label="Подъём",
            zorder=2,
        )
        for index in range(7):
            label_offset = max(max_dev * 0.025, 1.2)
            if bed_dev[index] > 0:
                ax.text(
                    index - width / 2,
                    bed_dev[index] + label_offset,
                    f"{int(bed_dev[index])}",
                    ha="center",
                    va="bottom",
                    fontsize=8,
                    color=_RHYTHM_BED,
                    fontweight="600",
                    clip_on=True,
                )
            if wake_dev[index] > 0:
                ax.text(
                    index + width / 2,
                    wake_dev[index] + label_offset,
                    f"{int(wake_dev[index])}",
                    ha="center",
                    va="bottom",
                    fontsize=8,
                    color=_RHYTHM_WAKE,
                    fontweight="600",
                    clip_on=True,
                )
    else:
        _draw_empty_state(ax, "Нет данных за эту неделю\nОтметьте сон, чтобы видеть стабильность")

    ax.set_xticks(x)
    ax.set_xticklabels(_week_day_labels(days), color=_TEXT, fontsize=10)
    ax.set_xlim(-0.6, 6.6)
    ax.set_ylim(0, max(max_dev * 1.15, _STABLE_MINUTES + 10))
    ax.set_title(
        f"Стабильность · {week_start.strftime('%d.%m')} – {week_end.strftime('%d.%m')}",
        color=_TEXT,
        fontsize=15,
        fontweight="600",
        pad=16,
    )
    ax.text(
        0.0,
        1.02,
        "Чем ниже столбец — тем ближе к вашей цели",
        transform=ax.transAxes,
        ha="left",
        fontsize=9,
        color=_TEXT_MUTED,
    )
    ax.set_ylabel("Минут от цели", color=_TEXT_MUTED, fontsize=11)
    _style_clean_axes(ax)
    ax.tick_params(axis="y", colors=_TEXT_MUTED, labelsize=10)
    ax.grid(True, axis="y", color=_GRID, linewidth=0.7, alpha=0.85)
    ax.set_axisbelow(True)
    ax.legend(
        handles=[
            Patch(facecolor=_RHYTHM_BED, edgecolor=_RHYTHM_BED, alpha=0.55, label="Отбой"),
            Patch(facecolor=_RHYTHM_WAKE, edgecolor=_RHYTHM_WAKE, alpha=0.75, label="Подъём"),
            Patch(facecolor=_RHYTHM_STABLE_BAND, edgecolor=_RHYTHM_STABLE_BAND, alpha=0.2, label="Зона стабильности"),
        ],
        loc="upper center",
        bbox_to_anchor=(0.5, -0.06),
        ncol=3,
        frameon=False,
        fontsize=9,
    )
    fig.tight_layout()
    fig.subplots_adjust(bottom=0.16, top=0.88)

    buffer = io.BytesIO()
    fig.savefig(buffer, format="png", dpi=150, facecolor=_BG)
    plt.close(fig)
    buffer.seek(0)
    return buffer
