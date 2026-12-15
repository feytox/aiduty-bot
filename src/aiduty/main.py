import logging
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager

from aiogram import Bot
from fastapi import FastAPI
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from aiduty.adapters import http, telegram
from aiduty.adapters.logchat import LogChat
from aiduty.config import Settings
from aiduty.core.chat import ChatPort
from aiduty.core.duty import DutyDesk
from aiduty.core.investigation import Investigator
from aiduty.core.retries import RetryPolicy
from aiduty.core.triage import Triager
from aiduty.infra.llm import create_model
from aiduty.infra.postgres import PostgresIncidentStore
from aiduty.infra.toolbox import toolbox_shell
from aiduty.infra.tracing import tracing_from

log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    settings = Settings()
    async with AsyncExitStack() as stack:
        pool = await stack.enter_async_context(
            AsyncConnectionPool(
                settings.database_url,
                kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
            )
        )
        store = PostgresIncidentStore(pool)
        await store.setup()
        checkpointer = AsyncPostgresSaver(pool)
        await checkpointer.setup()
        bot = await stack.enter_async_context(telegram_bot(settings))
        chat: ChatPort = telegram.TelegramChat(bot, settings.telegram_chat_id) if bot else LogChat()
        retry = RetryPolicy(settings.llm_max_retries)
        desk = DutyDesk(
            store=store,
            triager=Triager(create_model(settings, settings.model_cheap), retry),
            investigator=Investigator(
                create_model(settings, settings.model_strong),
                toolbox_shell(settings),
                settings.investigation_model_calls,
                retry,
                checkpointer,
            ),
            chat=chat,
            tracing=tracing_from(settings),
        )
        stack.push_async_callback(desk.close)
        if bot:
            await stack.enter_async_context(
                telegram.polling(
                    bot, desk, settings.telegram_chat_id, settings.telegram_allowed_user_ids
                )
            )
        app.state.token = settings.alertmanager_token.get_secret_value()
        app.state.desk = desk
        yield


@asynccontextmanager
async def telegram_bot(settings: Settings) -> AsyncIterator[Bot | None]:
    if settings.telegram_bot_token is None or settings.telegram_chat_id is None:
        log.info("Telegram is not configured, incidents go to the log")
        yield None
        return
    if not settings.telegram_allowed_user_ids:
        log.warning("TELEGRAM_ALLOWED_USER_IDS is empty, nobody can start an investigation")
    bot = Bot(settings.telegram_bot_token.get_secret_value())
    try:
        yield bot
    finally:
        await bot.session.close()


app = FastAPI(title="AIDuty Bot", lifespan=lifespan)
app.include_router(http.router)
