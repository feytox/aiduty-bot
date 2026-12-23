import json
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage

from aiduty.core.investigation import Report
from aiduty.core.telemetry import Usage
from aiduty.core.triage import InvestigationMode, Verdict
from aiduty.infra.tracing import Tracing
from evals.judge import Judge, Judgment, evaluate, render_request, summary
from evals.results import completed_trials
from evals.score import CommandResult, Trial

from .support import NO_WAIT, scripted, tool_call
from .test_investigation import CAUSE, REPORT


def completed(index: int, output: str) -> Trial:
    return Trial(
        run_id="run",
        scenario="api-scaled-to-zero",
        trial=index,
        expected_verdict=Verdict.NEEDS_HUMAN,
        triage=None,
        triage_usage=Usage("RUB"),
        mode=InvestigationMode.AUTO,
        report=Report.model_validate(REPORT),
        commands=[CommandResult(command="kubectl get deploy", output=output)],
        completed=True,
        rca_correct=True,
    )


def test_judge_only_sees_claims_and_actual_commands() -> None:
    request = json.loads(render_request(completed(1, "api-blue 2/2")))
    assert request == {
        "report": {
            **REPORT,
            "causes": [{k: v for k, v in CAUSE.items() if k != "suggested_command"}],
        },
        "commands": [{"command": "kubectl get deploy", "output": "api-blue 2/2"}],
    }


def test_rejects_legacy_reports_without_recorded_commands(tmp_path: Path) -> None:
    source = tmp_path / "run.jsonl"
    source.write_text(completed(1, "api-blue 0/0").model_dump_json(exclude={"commands"}))
    with pytest.raises(ValueError, match="command history"):
        completed_trials(source)


async def test_reviews_completed_reports_and_keeps_judge_errors(tmp_path: Path) -> None:
    source = tmp_path / "run.jsonl"
    destination = tmp_path / "judgments.jsonl"
    trials = [
        completed(1, "api-blue 0/0"),
        completed(2, "api-blue 0/0").model_copy(update={"completed": False}),
        completed(3, "api-blue 0/0"),
        completed(4, "api-blue 2/2"),
    ]
    content = "".join(t.model_dump_json() + "\n" for t in trials)
    source.write_text(content)
    model = scripted(
        [
            tool_call("Verdict", "v1", grounded=True, reason="Ноль реплик."),
            AIMessage(content="invalid"),
            tool_call("Verdict", "v2", grounded=False, reason="Обе реплики готовы."),
        ]
    )
    await evaluate(Judge(model, NO_WAIT, Tracing("RUB")), completed_trials(source), destination)

    assert source.read_text() == content
    results = [Judgment.model_validate_json(line) for line in destination.read_text().splitlines()]
    assert [r.trial for r in results] == [1, 3, 4]
    positive, failed, negative = results
    assert positive.verdict and positive.verdict.grounded
    assert failed.error and failed.verdict is None
    assert negative.verdict and not negative.verdict.grounded
    assert negative.verdict.reason == "Обе реплики готовы."
    assert all(r.usage.model_calls == 1 for r in results)
    assert summary(results) == "grounded_rate=0.33 (1/3) judge_errors=1"
    assert summary([]) == "grounded_rate=N/A (0/0) judge_errors=0"
