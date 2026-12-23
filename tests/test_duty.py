from datetime import timedelta

from langchain.agents.middleware import ShellToolMiddleware
from langchain_core.messages import AIMessage

from aiduty.core.alerts import AlertGroup
from aiduty.core.duty import DutyDesk
from aiduty.core.incidents import InvestigationState
from aiduty.core.investigation import SHELL_TOOL, Investigator
from aiduty.core.triage import Triager, Verdict
from aiduty.infra.tracing import Tracing

from .fakes import MemoryIncidentStore, RecordingChat
from .support import NO_WAIT, alertmanager_payload, scripted, tool_call
from .test_investigation import REPORT


def triage_reply(verdict: str, **extra: str) -> AIMessage:
    return tool_call("Triage", "t", verdict=verdict, summary="s", reason="r", **extra)


def make_desk(
    triage_replies: list[AIMessage], investigation_replies: list[AIMessage] | None = None
) -> tuple[DutyDesk, MemoryIncidentStore, RecordingChat]:
    store, chat = MemoryIncidentStore(), RecordingChat()
    investigator = Investigator(
        scripted(investigation_replies or []),
        ShellToolMiddleware(tool_name=SHELL_TOOL, shell_command=["bash"]),
        model_calls=3,
        retry=NO_WAIT,
    )
    desk = DutyDesk(
        store, Triager(scripted(triage_replies), NO_WAIT), investigator, chat, Tracing("RUB")
    )
    return desk, store, chat


def group(status: str = "firing", severity: str = "warning") -> AlertGroup:
    return AlertGroup.model_validate(alertmanager_payload(status, severity))


def restarted(previous: AlertGroup) -> AlertGroup:
    [alert] = previous.alerts
    later = alert.model_copy(update={"starts_at": alert.starts_at + timedelta(hours=1)})
    return previous.model_copy(update={"alerts": [later]})


async def test_warning_gets_a_card_without_investigation() -> None:
    desk, store, chat = make_desk([triage_reply("needs_human")])
    await desk.handle(group())
    [incident] = store.incidents.values()
    assert chat.kinds == ["announce"]
    assert incident.triage is not None and incident.triage.verdict == Verdict.NEEDS_HUMAN
    assert incident.chat_thread == "topic-1"
    assert incident.investigation == InvestigationState.NONE


async def test_critical_is_investigated_right_away() -> None:
    desk, store, chat = make_desk(
        [triage_reply("needs_human")], [tool_call("Report", "r", **REPORT)]
    )
    await desk.handle(group(severity="critical"))
    [incident] = store.incidents.values()
    assert chat.kinds == ["announce", "started", "report"]
    assert incident.investigation == InvestigationState.DONE
    assert incident.report is not None and incident.report.causes[0].component == "api-blue"
    assert not await desk.request_investigation(incident.id)


async def test_critical_noise_is_not_investigated() -> None:
    desk, _, chat = make_desk([triage_reply("noise")])
    await desk.handle(group(severity="critical"))
    assert chat.kinds == ["announce"]


async def test_repeated_notification_keeps_one_incident() -> None:
    desk, store, chat = make_desk([triage_reply("needs_human")])
    await desk.handle(group())
    await desk.handle(group())
    assert len(store.incidents) == 1
    assert chat.kinds == ["announce"]


async def test_alert_that_restarted_after_a_missed_resolve_opens_a_new_incident() -> None:
    desk, store, chat = make_desk([triage_reply("needs_human"), triage_reply("needs_human")])
    await desk.handle(group())
    await desk.handle(restarted(group()))
    first, second = store.incidents.values()
    assert (first.status, second.status) == ("resolved", "firing")
    assert chat.kinds == ["announce", "resolved", "announce"]


async def test_duplicate_of_unknown_incident_needs_a_human() -> None:
    desk, store, _ = make_desk([triage_reply("duplicate", duplicate_of="missing")])
    await desk.handle(group())
    [incident] = store.incidents.values()
    assert incident.triage is not None and incident.triage.verdict == Verdict.NEEDS_HUMAN


async def test_failed_triage_still_announces() -> None:
    desk, store, chat = make_desk([AIMessage(content="not a tool call")] * 2)
    await desk.handle(group())
    [incident] = store.incidents.values()
    assert chat.kinds == ["announce"]
    assert incident.triage is None


async def test_critical_is_investigated_even_if_triage_fails_twice() -> None:
    desk, store, chat = make_desk(
        [AIMessage(content="not a tool call")] * 2, [tool_call("Report", "r", **REPORT)]
    )
    await desk.handle(group(severity="critical"))
    [incident] = store.incidents.values()
    assert incident.triage is None
    assert chat.kinds == ["announce", "started", "report"]


async def test_resolved_notification_closes_the_incident() -> None:
    desk, store, chat = make_desk([triage_reply("needs_human")])
    await desk.handle(group())
    await desk.handle(group(status="resolved"))
    [incident] = store.incidents.values()
    assert incident.status == "resolved"
    assert chat.kinds == ["announce", "resolved"]


async def test_incident_that_never_reached_the_chat_resolves_quietly() -> None:
    desk, store, chat = make_desk([])
    incident, _ = await store.record_firing(group())
    await desk.handle(group(status="resolved"))
    assert store.incidents[incident.id].status == "resolved"
    assert chat.kinds == []


async def test_investigation_runs_once_at_a_time() -> None:
    desk, store, chat = make_desk([triage_reply("needs_human")])
    await desk.handle(group())
    [incident] = store.incidents.values()
    await store.start_investigation(incident.id)
    assert not await desk.request_investigation(incident.id)
    assert "started" not in chat.kinds
