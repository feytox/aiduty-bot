import asyncio
from collections.abc import AsyncIterator, Iterable
from contextlib import asynccontextmanager
from uuid import UUID

from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters.callback_data import CallbackData
from aiogram.types import (
    CallbackQuery,
    DisabledButton,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
from aiogram.utils.formatting import (
    Bold,
    Code,
    ExpandableBlockQuote,
    Text,
    TextLink,
    as_key_value,
    as_list,
    as_marked_list,
)

from aiduty.core.alerts import AlertGroup
from aiduty.core.duty import DutyDesk
from aiduty.core.incidents import Incident
from aiduty.core.investigation import Cause, CauseCategory, Investigation
from aiduty.core.telemetry import RunInfo
from aiduty.core.triage import Verdict

TOPIC_NAME_LIMIT = 128
TOPIC_COLORS = {"critical": 16478047, "warning": 16766590}
TOPIC_DEFAULT_COLOR = 7322096

VERDICTS = {
    Verdict.NOISE: "шум",
    Verdict.DUPLICATE: "дубль",
    Verdict.QUICK_FIX: "фикс одной командой",
    Verdict.NEEDS_HUMAN: "нужен человек",
}
CAUSES = {
    CauseCategory.BAD_DEPLOY: "неудачный деплой",
    CauseCategory.MISCONFIGURATION: "ошибка конфигурации",
    CauseCategory.RESOURCE_EXHAUSTION: "нехватка ресурсов",
    CauseCategory.DEPENDENCY_FAILURE: "сбой зависимости",
    CauseCategory.OVERLOAD: "перегрузка",
    CauseCategory.UNKNOWN: "не установлена",
}


class InvestigateCallback(CallbackData, prefix="investigate"):
    incident_id: UUID


def investigate_keyboard(incident_id: UUID, text: str = "Расследовать") -> InlineKeyboardMarkup:
    button = InlineKeyboardButton(
        text=text,
        callback_data=InvestigateCallback(incident_id=incident_id).pack(),
        style="primary",
    )
    return InlineKeyboardMarkup(inline_keyboard=[[button]])


def started_keyboard() -> InlineKeyboardMarkup:
    button = InlineKeyboardButton(text="Расследование запущено", disabled=DisabledButton())
    return InlineKeyboardMarkup(inline_keyboard=[[button]])


def run_footer(label: str, run: RunInfo) -> Text:
    usage = run.usage
    cost = "цена неизвестна" if usage.unpriced_calls else f"{usage.cost:.3g} {usage.currency}"
    parts: list[Text | str] = [
        f"{label}: вызовов модели {usage.model_calls}, "
        f"токенов {usage.input_tokens + usage.output_tokens}, {cost}"
    ]
    if run.trace_url:
        parts += [". ", TextLink("Трейс", url=run.trace_url)]
    return Text(*parts)


def alert_lines(group: AlertGroup) -> Iterable[Text]:
    for alert in group.firing:
        summary = alert.annotations.get("summary", alert.name)
        description = alert.annotations.get("description")
        yield Text(summary, f" ({description})" if description else "")


def topic_name(incident: Incident) -> str:
    return f"{incident.title}: {incident.group.severity}"[:TOPIC_NAME_LIMIT]


def card(incident: Incident, run: RunInfo) -> Text:
    triage = incident.triage
    head = Text(Bold(incident.title), f" ({incident.group.severity})")
    if triage is None:
        verdict = Text("Классификация не удалась, нужен человек.")
    else:
        verdict = as_list(
            as_key_value("Вердикт", VERDICTS[triage.verdict]),
            Text(triage.summary),
            as_key_value("Почему", triage.reason),
        )
    return as_list(
        head,
        verdict,
        as_marked_list(*alert_lines(incident.group)),
        run_footer("Классификация", run),
        sep="\n\n",
    )


def cause_details(cause: Cause) -> list[Text]:
    items: list[Text] = [
        as_list(
            as_key_value("Компонент", cause.component),
            as_key_value("Причина", CAUSES[cause.category]),
        ),
        Text(cause.description),
    ]
    if cause.suggested_command:
        items.append(Text("Предлагаемая команда: ", Code(cause.suggested_command)))
    if cause.evidence:
        items.append(ExpandableBlockQuote(as_marked_list(*cause.evidence)))
    return items


def report_messages(investigation: Investigation, run: RunInfo) -> list[Text]:
    report = investigation.report
    messages = [cause_details(cause) for cause in report.causes]
    messages[0] = [Bold("Результат расследования"), Text(report.summary), *messages[0]]
    messages[-1].append(run_footer("Расследование", run))
    return [as_list(*items, sep="\n\n") for items in messages]


class TelegramChat:
    def __init__(self, bot: Bot, chat_id: int) -> None:
        self._bot = bot
        self._chat_id = chat_id

    async def announce(self, incident: Incident, run: RunInfo) -> str:
        topic = await self._bot.create_forum_topic(
            self._chat_id,
            topic_name(incident),
            icon_color=TOPIC_COLORS.get(incident.group.severity, TOPIC_DEFAULT_COLOR),
        )
        await self._send(
            topic.message_thread_id,
            card(incident, run),
            reply_markup=None if incident.auto_investigate else investigate_keyboard(incident.id),
        )
        return str(topic.message_thread_id)

    async def investigation_started(self, incident: Incident) -> None:
        await self._send(self._thread(incident), Text("Расследую, это займёт пару минут."))

    async def report(self, incident: Incident, investigation: Investigation, run: RunInfo) -> None:
        for message in report_messages(investigation, run):
            await self._send(self._thread(incident), message)

    async def investigation_failed(self, incident: Incident) -> None:
        await self._send(
            self._thread(incident),
            Text("Расследование упало, подробности в логах агента."),
            reply_markup=investigate_keyboard(incident.id, "Повторить расследование"),
        )

    async def resolved(self, incident: Incident) -> None:
        thread = self._thread(incident)
        await self._send(thread, Text("Алерт прошёл."))
        await self._bot.close_forum_topic(self._chat_id, thread)

    @staticmethod
    def _thread(incident: Incident) -> int:
        if incident.chat_thread is None:
            raise ValueError(f"incident {incident.id} has no chat topic")
        return int(incident.chat_thread)

    async def _send(
        self, thread: int, content: Text, reply_markup: InlineKeyboardMarkup | None = None
    ) -> None:
        await self._bot.send_message(
            chat_id=self._chat_id,
            message_thread_id=thread,
            reply_markup=reply_markup,
            **content.as_kwargs(),
        )


def build_router(desk: DutyDesk, chat_id: int, allowed_user_ids: frozenset[int]) -> Router:
    router = Router()
    router.callback_query.filter(F.message.chat.id == chat_id)

    @router.callback_query(InvestigateCallback.filter())
    async def on_investigate(query: CallbackQuery, callback_data: InvestigateCallback) -> None:
        if query.from_user.id not in allowed_user_ids:
            await query.answer("Запускать расследование могут только дежурные.", show_alert=True)
            return
        if not await desk.request_investigation(callback_data.incident_id):
            await query.answer("Расследование уже запущено, завершено или алерт закрыт.")
            return
        await query.answer("Запускаю расследование")
        if isinstance(query.message, Message):
            await query.message.edit_reply_markup(reply_markup=started_keyboard())

    return router


@asynccontextmanager
async def polling(
    bot: Bot, desk: DutyDesk, chat_id: int, allowed_user_ids: frozenset[int]
) -> AsyncIterator[None]:
    dispatcher = Dispatcher()
    dispatcher.include_router(build_router(desk, chat_id, allowed_user_ids))
    task = asyncio.create_task(dispatcher.start_polling(bot, handle_signals=False))
    try:
        yield
    finally:
        await dispatcher.stop_polling()
        await task
