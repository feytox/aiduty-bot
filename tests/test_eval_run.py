from dataclasses import replace
from unittest.mock import AsyncMock

import pytest
from langchain_core.messages import AIMessage, ToolMessage

from aiduty.core.alerts import AlertGroup
from aiduty.core.investigation import SHELL_TOOL, Investigator
from aiduty.core.triage import InvestigationMode, OpenIncident, Triager, Verdict
from aiduty.infra.tracing import Tracing
from evals.run import Agent, command_results
from evals.scenarios import FAULTS, TRIAGE_CASES, TriageCase
from evals.score import CommandResult, Trial, summarize

from .support import NO_WAIT, alertmanager_payload, scripted, tool_call
from .test_investigation import REPORT, local_shell

API_SCALED = next(s for s in FAULTS if s.id == "api-scaled-to-zero")


def agent_with(*replies: AIMessage) -> Agent:
    return Agent(
        Triager(scripted(replies), NO_WAIT),
        Investigator(scripted([tool_call("Report", "r", **REPORT)]), local_shell(), 3, NO_WAIT),
        Tracing("RUB"),
    )


def test_command_results_match_tool_call_ids_and_exclude_report() -> None:
    messages = [
        tool_call(SHELL_TOOL, "a", command="echo first"),
        tool_call(SHELL_TOOL, "b", command="echo second"),
        ToolMessage(content="second", tool_call_id="b"),
        ToolMessage(content="first", tool_call_id="a"),
        tool_call("Report", "r", **REPORT),
        ToolMessage(content="report saved", tool_call_id="r"),
    ]
    assert command_results(messages) == [
        CommandResult(command="echo second", output="second"),
        CommandResult(command="echo first", output="first"),
    ]


async def test_trial_keeps_shell_output_for_review(firing_group: AlertGroup) -> None:
    agent = agent_with(tool_call("Triage", "t", verdict="needs_human", summary="s", reason="r"))
    model = scripted(
        [
            tool_call(SHELL_TOOL, "a", command="echo api-blue 0/0"),
            tool_call("Report", "r", **REPORT),
        ]
    )
    agent.investigator = Investigator(model, local_shell(), 3, NO_WAIT)
    trial = await agent.trial("run", API_SCALED, 1, firing_group)
    saved = Trial.model_validate_json(trial.model_dump_json())
    assert saved.completed
    assert len(saved.commands) == 1
    assert saved.commands[0].command == "echo api-blue 0/0"
    assert "api-blue 0/0" in saved.commands[0].output


@pytest.mark.parametrize("verdict", [Verdict.NOISE, Verdict.DUPLICATE])
async def test_skips_investigation_for_noise_and_known_duplicates(
    firing_group: AlertGroup, verdict: Verdict
) -> None:
    incident = OpenIncident("abc", "ProbeFailing", "Редиректы падают")
    scenario = replace(API_SCALED, open_incidents=(incident,))
    duplicate_of = incident.id if verdict == Verdict.DUPLICATE else None
    agent = agent_with(
        tool_call(
            "Triage", "t", verdict=verdict, summary="s", reason="r", duplicate_of=duplicate_of
        )
    )
    trial = await agent.trial("run", scenario, 1, firing_group)
    assert trial.mode == InvestigationMode.SKIP
    assert trial.investigation_usage is None
    assert not trial.rca_correct


async def test_warning_with_unknown_duplicate_gets_manual_investigation() -> None:
    group = AlertGroup.model_validate(alertmanager_payload(severity="warning"))
    agent = agent_with(
        tool_call("Triage", "t", verdict="duplicate", summary="s", reason="r", duplicate_of="bad")
    )
    trial = await agent.trial("run", API_SCALED, 1, group)
    assert trial.triage is not None and trial.triage.verdict == Verdict.NEEDS_HUMAN
    assert trial.triage.duplicate_of is None
    assert trial.mode == InvestigationMode.MANUAL
    assert trial.rca_correct


async def test_failed_triage_does_not_discard_successful_rca(firing_group: AlertGroup) -> None:
    agent = agent_with(AIMessage(content="invalid"), AIMessage(content="invalid"))
    trial = await agent.trial("run", API_SCALED, 1, firing_group)
    assert trial.triage_error and trial.triage is None
    assert trial.triage_usage.model_calls == 2
    assert trial.mode == InvestigationMode.AUTO
    assert trial.completed and trial.rca_correct


async def test_failed_investigation_keeps_triage_and_cost(firing_group: AlertGroup) -> None:
    reply = tool_call("Triage", "t", verdict="quick_fix", summary="s", reason="r")
    reply.response_metadata = {"token_usage": {"cost": 0.1}}
    agent = agent_with(reply)
    agent.investigator.investigate = AsyncMock(side_effect=TimeoutError())
    trial = await agent.trial("run", API_SCALED, 1, firing_group)
    assert trial.triage is not None and trial.triage.verdict == Verdict.QUICK_FIX
    assert trial.investigation_error and not trial.rca_correct
    assert trial.cost == pytest.approx(0.1)


@pytest.mark.parametrize("case", TRIAGE_CASES, ids=lambda case: case.id)
async def test_prepared_cases_only_measure_triage(case: TriageCase) -> None:
    agent = agent_with(
        tool_call(
            "Triage",
            "t",
            verdict=case.verdict,
            summary="s",
            reason="r",
            duplicate_of=case.duplicate_of,
        )
    )
    trial = await agent.trial("run", case, 1, case.group())
    assert trial.triage_correct and trial.mode == InvestigationMode.SKIP
    assert trial.investigation_usage is None and trial.rca_correct is None
    summary = summarize([trial], "RUB")
    assert summary.rca_accuracy is None and summary.passed
    assert summary.unnecessary_investigation_rate == 0


async def test_duplicate_must_reference_the_right_open_incident() -> None:
    case = next(c for c in TRIAGE_CASES if c.id == "duplicate-dependency")
    other = next(i for i in case.open_incidents if i.id != case.duplicate_of)
    agent = agent_with(
        tool_call(
            "Triage", "t", verdict="duplicate", summary="s", reason="r", duplicate_of=other.id
        )
    )
    trial = await agent.trial("run", case, 1, case.group())
    assert not trial.triage_correct
    assert trial.mode == InvestigationMode.SKIP


async def test_false_alarm_is_counted_without_investigating_the_live_stand(
    firing_group: AlertGroup,
) -> None:
    agent = agent_with(
        tool_call("Triage", "t1", verdict="needs_human", summary="s", reason="r"),
        tool_call("Triage", "t2", verdict="needs_human", summary="s", reason="r"),
    )
    case = next(c for c in TRIAGE_CASES if c.id == "test-notification")
    noise = await agent.trial("run", case, 1, case.group())
    fault = await agent.trial("run", API_SCALED, 1, firing_group)
    assert noise.mode == InvestigationMode.AUTO and noise.investigation_usage is None
    summary = summarize([noise, fault], "RUB")
    assert summary.unnecessary_investigation_rate == 1
    assert summary.rca_accuracy == 1 and summary.triage_accuracy == 0.5
    assert summary.per_class == {Verdict.NOISE: (0, 1), Verdict.NEEDS_HUMAN: (1, 1)}
    assert not summary.passed
