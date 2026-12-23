import re
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from statistics import mean

from pydantic import BaseModel, Field, computed_field

from aiduty.core.investigation import Cause, Report
from aiduty.core.telemetry import Usage
from aiduty.core.triage import InvestigationMode, Triage, Verdict

from .scenarios import ExpectedCause, Fault

RCA_THRESHOLD = 0.7
TRIAGE_THRESHOLD = 0.8


def matches(cause: Cause, expected: ExpectedCause) -> bool:
    component = cause.component.strip().lower()
    return (
        cause.category in expected.categories
        and any(
            component == name or component.startswith(f"{name}-") for name in expected.components
        )
        and re.search(expected.mention, "\n".join([cause.description, *cause.evidence])) is not None
    )


def rca_correct(report: Report, scenario: Fault) -> bool:
    all_found = all(any(matches(c, e) for c in report.causes) for e in scenario.causes)
    none_extra = all(any(matches(c, e) for e in scenario.causes) for c in report.causes)
    return all_found and none_extra and len(report.causes) <= len(scenario.causes)


class CommandResult(BaseModel):
    command: str
    output: str


class Trial(BaseModel):
    run_id: str
    scenario: str
    trial: int
    expected_verdict: Verdict
    expected_duplicate_of: str | None = None
    triage: Triage | None
    triage_usage: Usage
    mode: InvestigationMode
    triage_error: str | None = None
    triage_trace_url: str | None = None
    report: Report | None = None
    commands: list[CommandResult] = Field(default_factory=list)
    investigation_usage: Usage | None = None
    investigation_error: str | None = None
    investigation_trace_url: str | None = None
    completed: bool = False
    rca_correct: bool | None = None

    @computed_field
    @property
    def triage_correct(self) -> bool:
        if self.triage is None or self.triage.verdict != self.expected_verdict:
            return False
        return (
            self.expected_verdict != Verdict.DUPLICATE
            or self.triage.duplicate_of == self.expected_duplicate_of
        )

    @computed_field
    @property
    def cost(self) -> float:
        return self.triage_usage.cost + (
            self.investigation_usage.cost if self.investigation_usage else 0
        )


def mean_or_none(values: Sequence[float]) -> float | None:
    return mean(values) if values else None


def format_metric(value: float | None) -> str:
    return "N/A" if value is None else f"{value:.2f}"


@dataclass(frozen=True)
class Summary:
    trials: int
    triage_errors: int
    investigation_errors: int
    triage_accuracy: float
    rca_accuracy: float | None
    triage_actionable_rate: float | None
    unnecessary_investigation_rate: float | None
    completion_rate: float | None
    mean_model_calls: float | None
    mean_cost: float
    currency: str
    per_scenario: dict[str, tuple[int, int]]
    per_class: dict[Verdict, tuple[int, int]]

    @property
    def passed(self) -> bool:
        return self.triage_accuracy >= TRIAGE_THRESHOLD and (
            self.rca_accuracy is None or self.rca_accuracy >= RCA_THRESHOLD
        )

    def lines(self) -> list[str]:
        rows = [f"rca {name}: {ok}/{n}" for name, (ok, n) in sorted(self.per_scenario.items())]
        classes = [f"triage {v}: {ok}/{n}" for v, (ok, n) in sorted(self.per_class.items())]
        return [
            *rows,
            *classes,
            f"triage_errors={self.triage_errors}",
            f"investigation_errors={self.investigation_errors}",
            f"rca_accuracy={format_metric(self.rca_accuracy)} (threshold {RCA_THRESHOLD})",
            f"triage_accuracy={self.triage_accuracy:.2f} (threshold {TRIAGE_THRESHOLD})",
            f"triage_actionable_rate={format_metric(self.triage_actionable_rate)}",
            f"unnecessary_investigation_rate={format_metric(self.unnecessary_investigation_rate)}",
            f"completion_rate={format_metric(self.completion_rate)}",
            f"mean_model_calls={format_metric(self.mean_model_calls)}",
            f"mean_cost={self.mean_cost:.3g} {self.currency}",
            "PASS" if self.passed else "FAIL",
        ]


def summarize(trials: Sequence[Trial], currency: str) -> Summary:
    if not trials:
        raise ValueError("no trials to summarize")
    per_scenario: dict[str, list[bool]] = defaultdict(list)
    per_class: dict[Verdict, list[bool]] = defaultdict(list)
    faults = []
    unnecessary = []
    for trial in trials:
        per_class[trial.expected_verdict].append(trial.triage_correct)
        if trial.rca_correct is None:
            unnecessary.append(trial.mode == InvestigationMode.AUTO)
        else:
            faults.append(trial)
            per_scenario[trial.scenario].append(trial.rca_correct)
    return Summary(
        trials=len(trials),
        triage_errors=sum(t.triage_error is not None for t in trials),
        investigation_errors=sum(t.investigation_error is not None for t in trials),
        triage_accuracy=mean(t.triage_correct for t in trials),
        rca_accuracy=mean_or_none([t.rca_correct for t in trials if t.rca_correct is not None]),
        triage_actionable_rate=mean_or_none(
            [t.triage is not None and t.triage.actionable for t in faults]
        ),
        unnecessary_investigation_rate=mean_or_none(unnecessary),
        completion_rate=mean_or_none([t.completed for t in faults]),
        mean_model_calls=mean_or_none(
            [t.investigation_usage.model_calls if t.investigation_usage else 0 for t in faults]
        ),
        mean_cost=mean(t.cost for t in trials),
        currency=currency,
        per_scenario={name: (sum(oks), len(oks)) for name, oks in per_scenario.items()},
        per_class={v: (sum(oks), len(oks)) for v, oks in per_class.items()},
    )
