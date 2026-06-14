import io
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "axes.unicode_minus": False,
})

from bot.db.models import Activity, SleepLog
from bot.texts import GRAPH_METRICS_GUIDE
from bot.utils.energy import calculate_activity_load, calculate_recovery_score
from bot.utils.timezone import user_local_now

# Светлый минимализм
_BG = "#FFFFFF"
_GRID = "#E5E5EA"
_TEXT = "#1D1D1F"
_TEXT_MUTED = "#86868B"
_RECOVERY = "#34C759"
_LOAD = "#FF9500"
_BALANCE = "#007AFF"


def week_bounds(week_offset: int = 0) -> tuple[date, date]:
    today = datetime.now(timezone.utc).date()
    week_end = today + timedelta(weeks=week_offset)
    week_start = week_end - timedelta(days=6)
    return week_start, week_end


def graph_caption(week_offset: int = 0) -> str:
    week_start, week_end = week_bounds(week_offset)
    dates = f"📊 {week_start.strftime('%d.%m')} – {week_end.strftime('%d.%m')}"
    return f"{dates}\n\n{GRAPH_METRICS_GUIDE}"


def render_weekly_graph(
    sleeps: list[SleepLog],
    activities: list[Activity],
    week_offset: int = 0,
) -> io.BytesIO:
    week_start, week_end = week_bounds(week_offset)
    days = [week_start + timedelta(days=i) for i in range(7)]

    recovery_by_day: dict[datetime.date, float] = defaultdict(float)
    load_by_day: dict[datetime.date, float] = defaultdict(float)

    for sleep in sleeps:
        day = sleep.wake.astimezone(timezone.utc).date()
        recovery_by_day[day] += calculate_recovery_score(sleep)

    for activity in activities:
        day = activity.timestamp.astimezone(timezone.utc).date()
        load_by_day[day] += calculate_activity_load(activity)

    recovery_values = [recovery_by_day[d] for d in days]
    load_values = [load_by_day[d] for d in days]
    balance_values = [r - l for r, l in zip(recovery_values, load_values)]

    fig, ax = plt.subplots(figsize=(10, 5), facecolor=_BG)
    ax.set_facecolor(_BG)

    x = [datetime.combine(d, datetime.min.time()) for d in days]

    ax.plot(
        x, recovery_values,
        color=_RECOVERY, linewidth=2.2, marker="o", markersize=6,
        markerfacecolor=_RECOVERY, markeredgecolor=_BG, markeredgewidth=1.5,
        label="Восстановление",
    )
    ax.plot(
        x, load_values,
        color=_LOAD, linewidth=2.2, marker="o", markersize=6,
        markerfacecolor=_LOAD, markeredgecolor=_BG, markeredgewidth=1.5,
        linestyle="--", dashes=(6, 4),
        label="Нагрузка",
    )
    ax.plot(
        x, balance_values,
        color=_BALANCE, linewidth=2.2, marker="o", markersize=6,
        markerfacecolor=_BALANCE, markeredgecolor=_BG, markeredgewidth=1.5,
        label="Баланс",
    )

    ax.set_title(
        f"Энергия: {week_start.strftime('%d.%m')} – {week_end.strftime('%d.%m')}",
        color=_TEXT,
        fontsize=15,
        fontweight="600",
        pad=16,
    )
    ax.set_xlabel("День", color=_TEXT_MUTED, fontsize=11, labelpad=8)
    ax.set_ylabel("Баллы", color=_TEXT_MUTED, fontsize=11, labelpad=8)
    ax.tick_params(colors=_TEXT_MUTED, labelsize=10)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%d.%m"))

    ax.grid(True, color=_GRID, linewidth=0.8, alpha=0.9)
    ax.set_axisbelow(True)

    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color(_GRID)
    ax.spines["bottom"].set_color(_GRID)

    ax.legend(
        title="Обозначения",
        frameon=True,
        facecolor=_BG,
        edgecolor=_GRID,
        labelcolor=_TEXT,
        title_fontsize=10,
        fontsize=10,
        loc="upper left",
        framealpha=1,
    )

    fig.tight_layout()

    buffer = io.BytesIO()
    fig.savefig(buffer, format="png", dpi=150, facecolor=_BG, edgecolor=_BG)
    plt.close(fig)
    buffer.seek(0)
    return buffer
