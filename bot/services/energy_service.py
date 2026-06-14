from bot.ml.predictor import EnergyReport, build_energy_report, stage_label
from bot.ml.stages import MLStage
from bot.utils.energy import interpret_balance


def format_energy_report(report: EnergyReport) -> str:
    lines = [
        "⚡ <b>Статус энергии</b>",
        f"<i>За последние 24 часа · {stage_label(report.stage)}</i>",
        "",
    ]

    if report.sleep:
        hours = (report.sleep.wake - report.sleep.bed).total_seconds() / 3600
        lines.append(f"😴 Сон: {hours:.1f} ч · самооценка {report.sleep.score}/10")
        lines.append(
            f"🔋 Восстановлено после сна: <b>{report.balance.recovery_score:.0f}</b> баллов"
        )
    else:
        lines.append("😴 Сон: нет записи за сутки")
        lines.append("🔋 Восстановление: <b>0</b> баллов")

    lines.append(f"📉 Долг сна (7 дней): <b>{report.sleep_debt_hours:.1f}</b> ч")
    lines.append("")
    lines.append(
        f"🏋️ Потрачено на активность: <b>{report.balance.total_load:.0f}</b> баллов"
    )
    lines.append(
        f"✅ Запас по правилам: <b>{report.balance.balance:.0f}</b> баллов"
    )
    lines.append("")
    lines.append(
        f"🎯 Ваша энергия: <b>{report.predicted_energy:.0f}/100</b> "
        f"(уверенность: {report.confidence})"
    )

    if report.latest_checkin_score is not None:
        lines.append(f"📝 Последняя оценка: {report.latest_checkin_score}/10")

    if report.test_mae is not None:
        lines.append(f"📊 Точность модели: ±{report.test_mae:.0f} баллов (на отложенных данных)")
    elif report.mae is not None and report.stage != MLStage.RULES:
        lines.append(f"📊 Точность модели: ±{report.mae:.0f} баллов")

    if report.feature_hints:
        hints = ", ".join(report.feature_hints)
        lines.append(f"🔍 Сильнее всего влияют: {hints}")

    if report.forecast_low is not None and report.forecast_high is not None:
        lines.append(
            f"📅 Завтра утром (прогноз): <b>{report.forecast_low:.0f}–{report.forecast_high:.0f}</b>/100"
        )

    lines.append("")
    lines.append(interpret_balance(report.balance.balance))

    if report.stage == MLStage.RULES:
        remaining = 3 - report.checkin_count
        if remaining > 0:
            lines.append("")
            lines.append(
                f"💡 Отметьте энергию ещё {remaining} раз(а) — "
                "включится персональная калибровка"
            )
    elif report.stage == MLStage.CALIBRATED:
        remaining = 14 - report.checkin_count
        if remaining > 0:
            lines.append("")
            lines.append(
                f"💡 Ещё {remaining} оценок — и модель перейдёт на ML-прогноз"
            )

    return "\n".join(lines)
