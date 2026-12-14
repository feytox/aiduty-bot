from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from statistics import mean

from pydantic import BaseModel, computed_field

from aiduty.core.investigation import Report
from aiduty.core.telemetry import Usage
from aiduty.core.triage import InvestigationMode, Triage

from .scenarios import Scenario

THRESHOLD = 0.7


def rca_correct(report: Report, scenario: Scenario) -> bool:
    component = report.component.strip().lower()
    return report.cause_category in scenario.categories and any(
        component == name or component.startswith(f"{name}-") for name in scenario.components
    )


class Trial(BaseModel):
    run_id: str
    scenario: str
    trial: int
    triage: Triage | None
    triage_usage: Usage
    mode: InvestigationMode
    triage_error: str | None = None
    triage_trace_url: str | None = None
    report: Report | None = None
    investigation_usage: Usage | None = None
    investigation_error: str | None = None
    investigation_trace_url: str | None = None
    completed: bool = False
    rca_correct: bool = False

    @computed_field
    @property
    def cost(self) -> float:
        return self.triage_usage.cost + (
            self.investigation_usage.cost if self.investigation_usage else 0
        )


@dataclass(frozen=True)
class Summary:
    trials: int
    triage_errors: int
    investigation_errors: int
    rca_accuracy: float
    triage_actionable_rate: float
    completion_rate: float
    mean_model_calls: float
    mean_cost: float
    currency: str
    per_scenario: dict[str, tuple[int, int]]

    @property
    def passed(self) -> bool:
        return self.rca_accuracy >= THRESHOLD

    def lines(self) -> list[str]:
        rows = [f"{name}: {ok}/{total}" for name, (ok, total) in sorted(self.per_scenario.items())]
        verdict = "PASS" if self.passed else "FAIL"
        return [
            *rows,
            f"triage_errors={self.triage_errors}",
            f"investigation_errors={self.investigation_errors}",
            f"rca_accuracy={self.rca_accuracy:.2f} (threshold {THRESHOLD}, {verdict})",
            f"triage_actionable_rate={self.triage_actionable_rate:.2f}",
            f"completion_rate={self.completion_rate:.2f}",
            f"mean_model_calls={self.mean_model_calls:.1f}",
            f"mean_cost={self.mean_cost:.3g} {self.currency}",
        ]


def summarize(trials: Sequence[Trial], currency: str) -> Summary:
    if not trials:
        raise ValueError("no trials to summarize")
    per_scenario: dict[str, list[bool]] = defaultdict(list)
    for trial in trials:
        per_scenario[trial.scenario].append(trial.rca_correct)
    return Summary(
        trials=len(trials),
        triage_errors=sum(t.triage_error is not None for t in trials),
        investigation_errors=sum(t.investigation_error is not None for t in trials),
        rca_accuracy=mean(trial.rca_correct for trial in trials),
        triage_actionable_rate=mean(t.triage is not None and t.triage.actionable for t in trials),
        completion_rate=mean(trial.completed for trial in trials),
        mean_model_calls=mean(
            t.investigation_usage.model_calls if t.investigation_usage else 0 for t in trials
        ),
        mean_cost=mean(trial.cost for trial in trials),
        currency=currency,
        per_scenario={name: (sum(oks), len(oks)) for name, oks in per_scenario.items()},
    )
