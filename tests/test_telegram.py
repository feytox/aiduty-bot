from unittest.mock import AsyncMock
from uuid import uuid4

from aiogram import Bot

from aiduty.adapters.telegram import (
    InvestigateCallback,
    TelegramChat,
    card,
    investigate_keyboard,
    report_messages,
)
from aiduty.core.alerts import AlertGroup
from aiduty.core.incidents import Incident
from aiduty.core.investigation import Investigation, Report
from aiduty.core.telemetry import RunInfo, Usage
from aiduty.core.triage import Triage, Verdict

from .support import alertmanager_payload
from .test_investigation import CAUSE, REPORT

RUN = RunInfo(
    Usage("RUB", model_calls=1, input_tokens=900, output_tokens=100, cost=0.05), "http://t"
)


def test_card_shows_verdict_alerts_and_cost(firing_group: AlertGroup) -> None:
    triage = Triage(verdict=Verdict.QUICK_FIX, summary="Под api лежит", reason="0 реплик")
    incident = Incident(id=uuid4(), status="firing", group=firing_group, triage=triage)
    text = card(incident, RUN).as_html()
    assert "<b>ProbeFailing</b> (critical)" in text
    assert "<b>Вердикт:</b> фикс одной командой" in text
    assert "Больше половины проверок редиректа падают (Успешных проверок за 2 минуты: 0%)" in text
    assert 'вызовов модели 1, токенов 1000, 0.05 RUB. <a href="http://t">Трейс</a>' in text


def test_card_without_triage_asks_for_a_human(firing_group: AlertGroup) -> None:
    incident = Incident(id=uuid4(), status="firing", group=firing_group)
    assert "Классификация не удалась" in card(incident, RUN).as_html()


def test_report_escapes_model_text() -> None:
    report = Report.model_validate({**REPORT, "summary": "<script>x</script>"})
    [message] = report_messages(Investigation(report, [], True), RUN)
    text = message.as_html()
    assert "&lt;script&gt;" in text
    assert "<code>kubectl -n shortener scale deploy api-blue --replicas=2</code>" in text
    assert "<blockquote expandable>" in text


async def test_sends_each_cause_separately(firing_group: AlertGroup) -> None:
    bot = AsyncMock(spec=Bot)
    incident = Incident(id=uuid4(), status="firing", group=firing_group, chat_thread="42")
    long_cause = {**CAUSE, "evidence": ["x" * 3000]}
    report = Report.model_validate({**REPORT, "causes": [long_cause, long_cause, long_cause]})
    await TelegramChat(bot, 1).report(incident, Investigation(report, [], True), RUN)
    texts = [call.kwargs["text"] for call in bot.send_message.call_args_list]
    assert ["Результат расследования" in text for text in texts] == [True, False, False]
    assert ["Трейс" in text for text in texts] == [False, False, True]
    assert all("--replicas=2" in text and len(text) <= 4096 for text in texts)


def test_investigate_button_round_trips_incident_id() -> None:
    incident_id = uuid4()
    [[button]] = investigate_keyboard(incident_id).inline_keyboard
    assert button.callback_data is not None
    assert InvestigateCallback.unpack(button.callback_data).incident_id == incident_id


async def test_auto_investigation_offers_retry_only_after_failure(firing_group: AlertGroup) -> None:
    bot = AsyncMock(spec=Bot)
    bot.create_forum_topic.return_value.message_thread_id = 42
    chat = TelegramChat(bot, 1)
    triage = Triage(verdict=Verdict.NEEDS_HUMAN, summary="s", reason="r")
    incident = Incident(id=uuid4(), status="firing", group=firing_group, triage=triage)
    incident.chat_thread = await chat.announce(incident, RUN)
    assert bot.send_message.call_args.kwargs["reply_markup"] is None
    await chat.investigation_failed(incident)
    [[button]] = bot.send_message.call_args.kwargs["reply_markup"].inline_keyboard
    assert button.text == "Повторить расследование"
    assert InvestigateCallback.unpack(button.callback_data).incident_id == incident.id


async def test_warning_keeps_manual_start_when_triage_fails() -> None:
    bot = AsyncMock(spec=Bot)
    bot.create_forum_topic.return_value.message_thread_id = 42
    group = AlertGroup.model_validate(alertmanager_payload(severity="warning"))
    incident = Incident(id=uuid4(), status="firing", group=group)
    await TelegramChat(bot, 1).announce(incident, RUN)
    assert bot.send_message.call_args.kwargs["reply_markup"] == investigate_keyboard(incident.id)
