import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramNetworkError
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import ErrorEvent

from bot.config import load_settings
from bot.db.pool import close_pool, init_pool
from bot.db.repository import Repository
from bot.db.schema import init_schema
from bot.handlers.start import setup_routers
from bot.middlewares.db import RepositoryMiddleware
from bot.middlewares.latest_ui import LatestUiMiddleware
from bot.middlewares.user import UserMiddleware
from bot.services.reminders import init_reminders

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)

_START_BANNER = "════════════════════════════════════════"
_END_BANNER = "════════════════════════════════════════"

_TELEGRAM_RETRY_DELAY = 5.0
_scheduler = None


def _create_bot(settings) -> Bot:
    session = (
        AiohttpSession(proxy=settings.telegram_proxy)
        if settings.telegram_proxy
        else None
    )
    return Bot(
        token=settings.bot_token,
        session=session,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )


async def _wait_for_telegram(bot: Bot) -> str:
    while True:
        try:
            me = await bot.get_me()
            return f"@{me.username}" if me.username else f"id:{me.id}"
        except TelegramNetworkError as exc:
            logger.warning(
                "⏳ Telegram API недоступен: %s. Повтор через %s сек...",
                exc,
                int(_TELEGRAM_RETRY_DELAY),
            )
            await asyncio.sleep(_TELEGRAM_RETRY_DELAY)


async def main() -> None:
    global _scheduler
    settings = load_settings()
    bot: Bot | None = None

    logger.info(_START_BANNER)
    logger.info("🌙 LifeFlow — запуск")

    try:
        pool = await init_pool(settings.database_url)
        await init_schema(pool)
        settings.ml_models_dir.mkdir(parents=True, exist_ok=True)

        bot = _create_bot(settings)
        if settings.telegram_proxy:
            logger.info("🌐 Telegram proxy — %s", settings.telegram_proxy)

        dp = Dispatcher(storage=MemoryStorage())
        dp.update.middleware(RepositoryMiddleware())
        dp.update.middleware(UserMiddleware())
        dp.update.middleware(LatestUiMiddleware())
        dp.include_router(setup_routers())

        @dp.errors()
        async def on_error(event: ErrorEvent) -> None:
            logger.exception("❌ Ошибка обработки update: %s", event.exception)

        _scheduler = await init_reminders(bot, Repository(pool), settings.ml_models_dir)

        username = await _wait_for_telegram(bot)
        logger.info("🤖 Бот online — %s", username)
        logger.info("📡 Polling — активен")
        logger.info(_START_BANNER)

        await dp.start_polling(bot)

    except asyncio.CancelledError:
        logger.info("🛑 Получен сигнал остановки")
        raise

    finally:
        logger.info(_END_BANNER)
        logger.info("🔌 LifeFlow — завершение работы")

        if _scheduler is not None:
            _scheduler.shutdown(wait=False)

        await close_pool()

        if bot is not None:
            await bot.session.close()
            logger.info("🤖 Telegram-сессия — закрыта")

        logger.info("💤 LifeFlow — остановлен")
        logger.info(_END_BANNER)


if __name__ == "__main__":
    asyncio.run(main())
