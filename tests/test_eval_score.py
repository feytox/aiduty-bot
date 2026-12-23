import pytest

from aiduty.core.investigation import Report
from aiduty.core.telemetry import Usage
from aiduty.core.triage import InvestigationMode, Triage, Verdict
from evals.scenarios import FAULTS
from evals.score import Trial, rca_correct, summarize

from .test_investigation import CAUSE, REPORT

API_SCALED = next(s for s in FAULTS if s.id == "api-scaled-to-zero")
MULTIPLE = next(s for s in FAULTS if s.id == "api-multiple-faults")
SCALED = {**CAUSE, "description": "Deployment api-blue: spec.replicas=0", "evidence": []}
WRONG_PORT = {**CAUSE, "description": "В DATABASE_URL порт 5433 вместо 5432", "evidence": []}
LOW_MEMORY = {**CAUSE, "description": "Лимит памяти уменьшен до 6Mi", "evidence": []}
BROKEN_REVISION = {**CAUSE, "description": "Ревизия 2 задала порт 5433 и лимит 6Mi", "evidence": []}
SYMPTOM = {**CAUSE, "component": "eg", "category": "dependency_failure"}


def report_with(*causes: dict) -> Report:
    return Report.model_validate({**REPORT, "causes": causes})


@pytest.mark.parametrize(
    ("component", "category", "expected"),
    [
        ("api-blue", "misconfiguration", True),
        ("API", "misconfiguration", True),
        ("api-blue", "dependency_failure", False),
        ("apis", "misconfiguration", False),
        ("postgres", "misconfiguration", False),
    ],
)
def test_rca_needs_component_and_category(component: str, category: str, expected: bool) -> None:
    report = report_with({**CAUSE, "component": component, "category": category})
    assert rca_correct(report, API_SCALED) is expected


@pytest.mark.parametrize(
    ("causes", "expected"),
    [
        ([SCALED, WRONG_PORT, LOW_MEMORY], True),
        ([SCALED, BROKEN_REVISION], True),
        ([SCALED], False),
        ([SCALED, WRONG_PORT], False),
        ([SCALED, WRONG_PORT, LOW_MEMORY, SYMPTOM], False),
    ],
)
def test_rca_needs_every_cause_and_nothing_else(causes: list[dict], expected: bool) -> None:
    assert rca_correct(report_with(*causes), MULTIPLE) is expected


def test_extra_cause_of_the_expected_kind_is_wrong() -> None:
    assert rca_correct(report_with(CAUSE, WRONG_PORT), API_SCALED) is False


def test_listing_several_categories_for_one_fault_is_wrong() -> None:
    report = report_with(CAUSE, {**CAUSE, "category": "bad_deploy"})
    assert rca_correct(report, API_SCALED) is False


def test_summary_counts_per_scenario_and_threshold() -> None:
    trial = Trial(
        run_id="run",
        scenario="a",
        trial=1,
        mode=InvestigationMode.AUTO,
        expected_verdict=Verdict.NEEDS_HUMAN,
        triage=Triage(verdict=Verdict.NEEDS_HUMAN, summary="s", reason="r"),
        triage_usage=Usage("RUB", cost=0.1),
        investigation_usage=Usage("RUB", model_calls=4, cost=0.1),
        completed=True,
        rca_correct=True,
    )
    trials = [
        trial,
        trial.model_copy(update={"trial": 2, "rca_correct": False}),
        trial.model_copy(update={"scenario": "b", "triage": None, "triage_error": "invalid"}),
        Trial(
            run_id="run",
            scenario="b",
            trial=2,
            mode=InvestigationMode.AUTO,
            expected_verdict=Verdict.NEEDS_HUMAN,
            triage=trial.triage,
            rca_correct=False,
            triage_usage=Usage("RUB"),
            investigation_error="RateLimitError()",
        ),
    ]
    summary = summarize(trials, "RUB")
    assert summary.per_scenario == {"a": (1, 2), "b": (1, 2)}
    assert summary.triage_errors == summary.investigation_errors == 1
    assert summary.triage_accuracy == pytest.approx(3 / 4)
    assert summary.triage_actionable_rate == pytest.approx(3 / 4)
    assert summary.rca_accuracy == pytest.approx(2 / 4)
    assert not summary.passed
    assert summary.mean_cost == pytest.approx(0.15)


@pytest.mark.parametrize(
    ("category", "expected"),
    [("dependency_failure", True), ("misconfiguration", True), ("overload", False)],
)
def test_postgres_down_accepts_both_readings(category: str, expected: bool) -> None:
    postgres_down = next(s for s in FAULTS if s.id == "postgres-down")
    report = report_with({**CAUSE, "component": "postgres", "category": category})
    assert rca_correct(report, postgres_down) is expected
