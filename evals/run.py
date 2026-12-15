import argparse
import asyncio
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from langchain_core.messages import AIMessage, AnyMessage, ToolMessage

from aiduty.config import AgentSettings
from aiduty.core.alerts import AlertGroup
from aiduty.core.investigation import SHELL_TOOL, Investigator
from aiduty.core.retries import RetryPolicy
from aiduty.core.triage import InvestigationMode, Triager, investigation_mode
from aiduty.infra.llm import create_model
from aiduty.infra.toolbox import toolbox_shell
from aiduty.infra.tracing import Tracing, tracing_from

from . import stand
from .results import RUN_ID_FORMAT, save, session_id
from .scenarios import SCENARIOS, Fault, Scenario, TriageCase
from .score import CommandResult, Trial, rca_correct

AGENT_KUBECONFIG = Path(".kube/agent.yaml")


def command_results(messages: Sequence[AnyMessage]) -> list[CommandResult]:
    pending = {}
    results = []
    for message in messages:
        if isinstance(message, AIMessage):
            for call in message.tool_calls:
                if call["name"] == SHELL_TOOL and isinstance(call["args"].get("command"), str):
                    pending[call["id"]] = call["args"]["command"]
        elif isinstance(message, ToolMessage) and message.tool_call_id in pending:
            command = pending.pop(message.tool_call_id)
            results.append(CommandResult(command=command, output=message.text))
    return results


@dataclass
class Agent:
    triager: Triager
    investigator: Investigator
    tracing: Tracing

    @classmethod
    def from_settings(cls, settings: AgentSettings) -> "Agent":
        retry = RetryPolicy(settings.llm_max_retries)
        return cls(
            triager=Triager(create_model(settings, settings.model_cheap), retry),
            investigator=Investigator(
                create_model(settings, settings.model_strong),
                toolbox_shell(settings),
                settings.investigation_model_calls,
                retry,
            ),
            tracing=tracing_from(settings),
        )

    async def trial(self, run_id: str, scenario: Scenario, index: int, group: AlertGroup) -> Trial:
        session = session_id(run_id, scenario.id, index)
        tags = ["eval", scenario.id]
        triage_error = None
        with self.tracing.run("triage", session, tags) as run:
            try:
                triage = await self.triager.classify(group, scenario.open_incidents, run.config)
            except Exception as error:
                triage = None
                triage_error = repr(error)
        trial = Trial(
            run_id=run_id,
            scenario=scenario.id,
            trial=index,
            expected_verdict=scenario.verdict,
            expected_duplicate_of=scenario.duplicate_of,
            triage=triage,
            triage_error=triage_error,
            triage_trace_url=self.tracing.trace_url(run.trace_id),
            triage_usage=run.usage,
            mode=investigation_mode(group, triage),
        )
        self.tracing.score(run.trace_id, "triage_correct", trial.triage_correct, scenario.verdict)
        if not isinstance(scenario, Fault):
            return trial

        trial.rca_correct = False
        if trial.mode == InvestigationMode.SKIP:
            return trial

        with self.tracing.run("investigation", session, tags) as run:
            try:
                investigation = await self.investigator.investigate(
                    group, triage, session, run.config
                )
            except Exception as error:
                trial.investigation_error = repr(error)
            else:
                trial.report = investigation.report
                trial.commands = command_results(investigation.messages)
                trial.completed = investigation.completed
                trial.rca_correct = rca_correct(investigation.report, scenario)
        trial.investigation_trace_url = self.tracing.trace_url(run.trace_id)
        trial.investigation_usage = run.usage
        expected = f"{'|'.join(scenario.components)} / {'|'.join(scenario.categories)}"
        self.tracing.score(run.trace_id, "rca_correct", trial.rca_correct, f"expected {expected}")
        return trial

    async def trials(
        self, run_id: str, scenario: Scenario, group: AlertGroup, runs: int
    ) -> list[Trial]:
        trials = []
        for index in range(1, runs + 1):
            trial = await self.trial(run_id, scenario, index, group)
            trials.append(trial)
            print(
                f"{scenario.id} #{index}: {trial.mode} triage_correct={trial.triage_correct} "
                f"rca_correct={trial.rca_correct}"
            )
            if trial.triage_error:
                print(f"triage_error={trial.triage_error}")
            if trial.investigation_error:
                print(f"investigation_error={trial.investigation_error}")
        return trials


async def evaluate(scenarios: list[Scenario], runs: int, agent: Agent | None) -> None:
    run_id = datetime.now(UTC).strftime(RUN_ID_FORMAT)
    trials: list[Trial] = []
    faults = [s for s in scenarios if isinstance(s, Fault)]
    if faults:
        with stand.traffic():
            for fault in faults:
                async with stand.fault(fault) as group:
                    if agent is None:
                        print(f"{fault.id}: {fault.alert} fired, skipping the agent")
                    else:
                        trials.extend(await agent.trials(run_id, fault, group, runs))
        await asyncio.to_thread(stand.wait_until_quiet)
    if agent is None:
        return
    for case in scenarios:
        if isinstance(case, TriageCase):
            trials.extend(await agent.trials(run_id, case, case.group(), runs))
    agent.tracing.flush()
    save(run_id, trials, agent.tracing.currency)


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate investigation and alert triage")
    parser.add_argument("--scenario", action="append", choices=[s.id for s in SCENARIOS])
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument(
        "--stand-only", action="store_true", help="check that faults fire alerts, no model calls"
    )
    args = parser.parse_args()
    scenarios = [s for s in SCENARIOS if not args.scenario or s.id in args.scenario]
    if args.runs < 1:
        parser.error("--runs must be positive")
    if args.stand_only and not any(isinstance(s, Fault) for s in scenarios):
        parser.error("--stand-only requires a live fault scenario")
    agent = None
    if not args.stand_only:
        settings = AgentSettings(kubeconfig=AGENT_KUBECONFIG)
        agent = Agent.from_settings(settings)
    asyncio.run(evaluate(scenarios, args.runs, agent))


if __name__ == "__main__":
    main()
