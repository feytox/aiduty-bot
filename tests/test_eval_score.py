import pytest

from aiduty.core.investigation import Report
from evals.scenarios import SCENARIOS
from evals.score import Trial, rca_correct, summarize

from .test_investigation import REPORT

API_SCALED = next(s for s in SCENARIOS if s.id == "api-scaled-to-zero")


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
    report = Report.model_validate({**REPORT, "component": component, "cause_category": category})
    assert rca_correct(report, API_SCALED) is expected


def test_summary_counts_per_scenario_and_threshold() -> None:
    trials = [
        Trial("a", True, True, True, 4, 0.1),
        Trial("a", False, True, False, 6, 0.3),
        Trial("b", True, False, True, 5, 0.2),
        Trial("b", False, False, False, 0, 0.0, error="RateLimitError()"),
    ]
    summary = summarize(trials, "RUB")
    assert summary.per_scenario == {"a": (1, 2), "b": (1, 2)}
    assert summary.errors == 1
    assert summary.rca_accuracy == pytest.approx(2 / 4)
    assert not summary.passed
    assert summary.mean_cost == pytest.approx(0.15)


@pytest.mark.parametrize(
    ("category", "expected"),
    [("dependency_failure", True), ("misconfiguration", True), ("overload", False)],
)
def test_postgres_down_accepts_both_readings(category: str, expected: bool) -> None:
    postgres_down = next(s for s in SCENARIOS if s.id == "postgres-down")
    report = Report.model_validate({**REPORT, "component": "postgres", "cause_category": category})
    assert rca_correct(report, postgres_down) is expected
