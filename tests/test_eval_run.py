from dataclasses import replace
from unittest.mock import AsyncMock

import pytest
from langchain_core.messages import AIMessage

from aiduty.core.alerts import AlertGroup
from aiduty.core.investigation import Investigator
from aiduty.core.triage import InvestigationMode, OpenIncident, Triager, Verdict
from aiduty.infra.tracing import Tracing
from evals.run import Agent
from evals.scenarios import SCENARIOS

from .support import NO_WAIT, alertmanager_payload, scripted, tool_call
from .test_investigation import REPORT, local_shell

API_SCALED = next(s for s in SCENARIOS if s.id == "api-scaled-to-zero")


def agent_with(*replies: AIMessage) -> Agent:
    return Agent(
        Triager(scripted(replies), NO_WAIT),
        Investigator(scripted([tool_call("Report", "r", **REPORT)]), local_shell(), 3, NO_WAIT),
        Tracing("RUB"),
    )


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
