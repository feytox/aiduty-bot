import argparse
import asyncio
import json
import subprocess
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from aiduty.config import AgentSettings
from aiduty.core.alerts import AlertGroup
from aiduty.core.investigation import Investigator
from aiduty.core.retries import RetryPolicy
from aiduty.core.triage import Triager
from aiduty.infra.llm import create_model
from aiduty.infra.toolbox import toolbox_shell
from aiduty.infra.tracing import Tracing, tracing_from

from . import stand
from .scenarios import SCENARIOS, Scenario
from .score import ACTIONABLE, Trial, rca_correct, summarize

RESULTS_DIR = Path(__file__).parent / "results"
RESULTS_TABLE = Path(__file__).parent / "results.tsv"
AGENT_KUBECONFIG = Path(".kube/agent.yaml")
ALERT_TIMEOUT_SECONDS = 900
QUIET_TIMEOUT_SECONDS = 600


class Agent:
    def __init__(self, settings: AgentSettings, tracing: Tracing) -> None:
        self.tracing = tracing
        retry = RetryPolicy(settings.llm_max_retries)
        self.triager = Triager(create_model(settings, "cheap"), retry)
        self.investigator = Investigator(
            create_model(settings, "strong"),
            toolbox_shell(settings),
            settings.investigation_model_calls,
            retry,
        )

    async def trial(
        self, run_id: str, scenario: Scenario, index: int, group: AlertGroup
    ) -> tuple[Trial, dict]:
        try:
            return await self._trial(run_id, scenario, index, group)
        except Exception as error:
            trial = Trial(scenario.id, False, False, False, 0, 0.0, error=repr(error))
            return trial, {**asdict(trial), "run_id": run_id, "trial": index}

    async def _trial(
        self, run_id: str, scenario: Scenario, index: int, group: AlertGroup
    ) -> tuple[Trial, dict]:
        session = f"eval-{run_id}-{scenario.id}-{index}"
        tags = ["eval", scenario.id]
        with self.tracing.run("triage", session, tags) as triage_run:
            triage = await self.triager.classify(group, [], triage_run.config)
        with self.tracing.run("investigation", session, tags) as traced:
            investigation = await self.investigator.investigate(
                group, triage, session, traced.config
            )
        correct = rca_correct(investigation.report, scenario)
        expected = f"{'|'.join(scenario.components)} / {'|'.join(scenario.categories)}"
        self.tracing.score(traced.trace_id, "rca_correct", correct, f"expected {expected}")
        trial = Trial(
            scenario=scenario.id,
            rca_correct=correct,
            triage_actionable=triage.verdict in ACTIONABLE,
            completed=investigation.completed,
            model_calls=traced.usage.model_calls,
            cost=traced.usage.cost + triage_run.usage.cost,
        )
        return trial, {
            **asdict(trial),
            "run_id": run_id,
            "trial": index,
            "triage": triage.model_dump(mode="json"),
            "report": investigation.report.model_dump(mode="json"),
            "trace_url": self.tracing.trace_url(traced.trace_id),
        }


async def evaluate(scenarios: list[Scenario], runs: int, agent: Agent | None) -> None:
    run_id = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    trials: list[Trial] = []
    records: list[dict] = []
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
                    trial, record = await agent.trial(run_id, scenario, index, group)
                    error = f" error={trial.error}" if trial.error else ""
                    print(f"{scenario.id} #{index}: rca_correct={trial.rca_correct}{error}")
                    trials.append(trial)
                    records.append(record)
    if agent:
        agent.tracing.flush()
        save(run_id, trials, records, agent.tracing.currency)


def save(run_id: str, trials: list[Trial], records: list[dict], currency: str) -> None:
    RESULTS_DIR.mkdir(exist_ok=True)
    with (RESULTS_DIR / f"{run_id}.jsonl").open("w") as file:
        for record in records:
            file.write(json.dumps(record, ensure_ascii=False) + "\n")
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
        agent = Agent(settings, tracing_from(settings))
    asyncio.run(evaluate(scenarios, args.runs, agent))


if __name__ == "__main__":
    main()
