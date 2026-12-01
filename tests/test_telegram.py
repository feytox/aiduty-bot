from uuid import uuid4

from aiduty.adapters.telegram import InvestigateCallback, card, investigate_keyboard, report_message
from aiduty.core.alerts import AlertGroup
from aiduty.core.incidents import Incident
from aiduty.core.investigation import Investigation, Report
from aiduty.core.telemetry import RunInfo, Usage
from aiduty.core.triage import Triage, Verdict

from .test_investigation import REPORT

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
    text = report_message(Investigation(report, [], True), RUN).as_html()
    assert "&lt;script&gt;" in text
    assert "<code>kubectl -n shortener scale deploy api-blue --replicas=2</code>" in text
    assert "<blockquote expandable>" in text


def test_investigate_button_round_trips_incident_id() -> None:
    incident_id = uuid4()
    [[button]] = investigate_keyboard(incident_id).inline_keyboard
    assert button.callback_data is not None
    assert InvestigateCallback.unpack(button.callback_data).incident_id == incident_id
