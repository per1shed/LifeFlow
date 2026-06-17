from aiogram import Router
from aiogram.types import CallbackQuery

from bot.keyboards.keyboards import ReminderCallback
from bot.utils.ui_context import _safe_delete_message

router = Router(name="reminders")


@router.callback_query(ReminderCallback.filter())
async def reminder_callback(
    callback: CallbackQuery,
    callback_data: ReminderCallback,
) -> None:
    if not callback.message or callback_data.action not in {"dismiss", "morning_dismiss"}:
        await callback.answer()
        return

    await _safe_delete_message(
        callback.bot,
        callback.message.chat.id,
        callback.message.message_id,
    )
    await callback.answer()
