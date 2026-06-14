from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject

from bot.db.repository import Repository


class UserMiddleware(BaseMiddleware):
    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        repo: Repository = data["repo"]
        from_user = data.get("event_from_user")

        if from_user is not None:
            # db_user — чтобы не конфликтовать с aiogram data["user"] (Telegram User)
            data["db_user"] = await repo.get_or_create_user(from_user.id)

        return await handler(event, data)
