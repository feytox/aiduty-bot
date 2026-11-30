import asyncio
import logging
import secrets
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from typing import Annotated

from aiogram import Bot, Dispatcher
from fastapi import Depends, FastAPI, Header, HTTPException, Request, status
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from .alerts import AlertGroup
from .config import Settings
from .duty import ChatPort, DutyDesk
from .incidents import PostgresIncidentStore
from .investigation import Investigator, toolbox_shell
from .llm import create_model
from .logchat import LogChat
from .telegram import TelegramChat, build_router
from .tracing import tracing_from
from .triage import Triager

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
        chat: ChatPort = TelegramChat(bot, settings.telegram_chat_id) if bot else LogChat()
        desk = DutyDesk(
            store=store,
            triager=Triager(create_model(settings, "cheap")),
            investigator=Investigator(
                create_model(settings, "strong"),
                toolbox_shell(settings),
                settings.investigation_model_calls,
                checkpointer,
            ),
            chat=chat,
            tracing=tracing_from(settings),
        )
        stack.push_async_callback(desk.close)
        if bot:
            await stack.enter_async_context(telegram_polling(bot, desk, settings))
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


@asynccontextmanager
async def telegram_polling(bot: Bot, desk: DutyDesk, settings: Settings) -> AsyncIterator[None]:
    dispatcher = Dispatcher()
    dispatcher.include_router(
        build_router(desk, settings.telegram_chat_id, settings.telegram_allowed_user_ids)
    )
    polling = asyncio.create_task(dispatcher.start_polling(bot, handle_signals=False))
    try:
        yield
    finally:
        await dispatcher.stop_polling()
        await polling


app = FastAPI(title="AIDuty Bot", lifespan=lifespan)


def authorize(request: Request, authorization: Annotated[str, Header()] = "") -> None:
    if not secrets.compare_digest(authorization, f"Bearer {request.app.state.token}"):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid token")


def get_desk(request: Request) -> DutyDesk:
    return request.app.state.desk


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/alerts", status_code=status.HTTP_202_ACCEPTED, dependencies=[Depends(authorize)])
async def receive_alerts(
    group: AlertGroup, desk: Annotated[DutyDesk, Depends(get_desk)]
) -> dict[str, str]:
    desk.submit(group)
    return {"status": "accepted"}
