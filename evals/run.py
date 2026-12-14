import argparse
import asyncio
import subprocess
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from aiduty.config import AgentSettings
from aiduty.core.alerts import AlertGroup
from aiduty.core.investigation import Investigator
from aiduty.core.retries import RetryPolicy
from aiduty.core.triage import InvestigationMode, Triager, investigation_mode
from aiduty.infra.llm import create_model
from aiduty.infra.toolbox import toolbox_shell
from aiduty.infra.tracing import Tracing, tracing_from

from . import stand
from .scenarios import SCENARIOS, Scenario
from .score import Trial, rca_correct, summarize

RESULTS_DIR = Path(__file__).parent / "results"
RESULTS_TABLE = Path(__file__).parent / "results.tsv"
AGENT_KUBECONFIG = Path(".kube/agent.yaml")
ALERT_TIMEOUT_SECONDS = 900
QUIET_TIMEOUT_SECONDS = 600


@dataclass
class Agent:
    triager: Triager
    investigator: Investigator
    tracing: Tracing

    @classmethod
    def from_settings(cls, settings: AgentSettings) -> "Agent":
        retry = RetryPolicy(settings.llm_max_retries)
        return cls(
            triager=Triager(create_model(settings, "cheap"), retry),
            investigator=Investigator(
                create_model(settings, "strong"),
                toolbox_shell(settings),
                settings.investigation_model_calls,
                retry,
            ),
            tracing=tracing_from(settings),
        )

    async def trial(self, run_id: str, scenario: Scenario, index: int, group: AlertGroup) -> Trial:
        session = f"eval-{run_id}-{scenario.id}-{index}"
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
            triage=triage,
            triage_error=triage_error,
            triage_trace_url=self.tracing.trace_url(run.trace_id),
            triage_usage=run.usage,
            mode=investigation_mode(group, triage),
        )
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
                trial.completed = investigation.completed
                trial.rca_correct = rca_correct(investigation.report, scenario)
        trial.investigation_trace_url = self.tracing.trace_url(run.trace_id)
        trial.investigation_usage = run.usage
        expected = f"{'|'.join(scenario.components)} / {'|'.join(scenario.categories)}"
        self.tracing.score(run.trace_id, "rca_correct", trial.rca_correct, f"expected {expected}")
        return trial


async def evaluate(scenarios: list[Scenario], runs: int, agent: Agent | None) -> None:
    run_id = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    trials: list[Trial] = []
    with stand.traffic():
        for scenario in scenarios:
            print(f"{scenario.id}: waiting for a quiet stand", flush=True)
            await asyncio.to_thread(stand.wait_until_quiet, QUIET_TIMEOUT_SECONDS)
            with stand.fault(scenario):
                print(f"{scenario.id}: fault injected, waiting for {scenario.alert}", flush=True)
                alerts = await asyncio.to_thread(
                    stand.wait_for_alert, scenario.alert, ALERT_TIMEOUT_SECONDS
                )
                group = stand.alert_group(scenario, alerts)
                if agent is None:
                    print(f"{scenario.id}: {scenario.alert} fired, skipping the agent")
                    continue
                for index in range(1, runs + 1):
                    trial = await agent.trial(run_id, scenario, index, group)
                    trials.append(trial)
                    print(f"{scenario.id} #{index}: {trial.mode} rca_correct={trial.rca_correct}")
                    if trial.triage_error:
                        print(f"triage_error={trial.triage_error}")
                    if trial.investigation_error:
                        print(f"investigation_error={trial.investigation_error}")
    if agent:
        agent.tracing.flush()
        save(run_id, trials, agent.tracing.currency)


def save(run_id: str, trials: list[Trial], currency: str) -> None:
    RESULTS_DIR.mkdir(exist_ok=True)
    with (RESULTS_DIR / f"{run_id}.jsonl").open("w") as file:
        for trial in trials:
            file.write(trial.model_dump_json() + "\n")
    summary = summarize(trials, currency)
    print("\n".join(summary.lines()))
    commit = subprocess.run(
        ["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=True
    ).stdout.strip()
    header = (
        "run_id\tcommit\ttrials\trca_accuracy\ttriage_actionable\tmodel_calls\tcost\tcurrency\n"
    )
    new_table = not RESULTS_TABLE.exists()
    with RESULTS_TABLE.open("a") as table:
        if new_table:
            table.write(header)
        table.write(
            f"{run_id}\t{commit}\t{summary.trials}\t{summary.rca_accuracy:.2f}\t"
            f"{summary.triage_actionable_rate:.2f}\t{summary.mean_model_calls:.1f}\t"
            f"{summary.mean_cost:.4g}\t{summary.currency}\n"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate the agent on faults in the live stand")
    parser.add_argument("--scenario", action="append", choices=[s.id for s in SCENARIOS])
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument(
        "--stand-only", action="store_true", help="check that faults fire alerts, no model calls"
    )
    args = parser.parse_args()
    scenarios = [s for s in SCENARIOS if not args.scenario or s.id in args.scenario]
    agent = None
    if not args.stand_only:
        settings = AgentSettings(kubeconfig=AGENT_KUBECONFIG)
        agent = Agent.from_settings(settings)
    asyncio.run(evaluate(scenarios, args.runs, agent))


if __name__ == "__main__":
    main()
