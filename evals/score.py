from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from statistics import mean

from aiduty.core.investigation import Report
from aiduty.core.triage import Verdict

from .scenarios import Scenario

THRESHOLD = 0.7
ACTIONABLE = {Verdict.QUICK_FIX, Verdict.NEEDS_HUMAN}


def rca_correct(report: Report, scenario: Scenario) -> bool:
    component = report.component.strip().lower()
    return report.cause_category in scenario.categories and any(
        component == name or component.startswith(f"{name}-") for name in scenario.components
    )


@dataclass(frozen=True)
class Trial:
    scenario: str
    rca_correct: bool
    triage_actionable: bool
    completed: bool
    model_calls: int
    cost: float
    error: str | None = None


@dataclass(frozen=True)
class Summary:
    trials: int
    errors: int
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
            f"errors={self.errors} (counted as wrong)",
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
        errors=sum(trial.error is not None for trial in trials),
        rca_accuracy=mean(trial.rca_correct for trial in trials),
        triage_actionable_rate=mean(trial.triage_actionable for trial in trials),
        completion_rate=mean(trial.completed for trial in trials),
        mean_model_calls=mean(trial.model_calls for trial in trials),
        mean_cost=mean(trial.cost for trial in trials),
        currency=currency,
        per_scenario={name: (sum(oks), len(oks)) for name, oks in per_scenario.items()},
    )
