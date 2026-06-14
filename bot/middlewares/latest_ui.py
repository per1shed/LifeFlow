from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, TelegramObject

from bot.db.models import User
from bot.db.repository import Repository
from bot.texts import STALE_MESSAGE_ALERT
from bot.utils.ui_context import _safe_delete_message, refresh_tracked_ui


class LatestUiMiddleware(BaseMiddleware):
    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        if not isinstance(event, CallbackQuery) or not event.message:
            return await handler(event, data)

        if event.data and (event.data.startswith("g:") or event.data.startswith("r:")):
            return await handler(event, data)

        state: FSMContext | None = data.get("state")
        if state is None:
            return await handler(event, data)

        tracked_id = (await state.get_data()).get("ui_message_id")
        if tracked_id and event.message.message_id != tracked_id:
            db_user: User | None = data.get("db_user")
            repo: Repository | None = data.get("repo")
            await _safe_delete_message(
                event.bot,
                event.message.chat.id,
                event.message.message_id,
            )
            if db_user is not None:
                await refresh_tracked_ui(
                    event.bot,
                    event.message.chat.id,
                    state,
                    db_user,
                    repo,
                )
            await event.answer(STALE_MESSAGE_ALERT, show_alert=True)
            return None

        return await handler(event, data)
