import csv
import subprocess
from pathlib import Path

from pydantic import ValidationError

from .score import Trial, format_metric, summarize

RUN_ID_FORMAT = "%Y%m%dT%H%M%SZ"
RESULTS_DIR = Path(__file__).parent / "results"
RESULTS_TABLE = Path(__file__).parent / "results.tsv"


def session_id(run_id: str, scenario: str, trial: int) -> str:
    return f"eval-{run_id}-{scenario}-{trial}"


def save(run_id: str, trials: list[Trial], currency: str) -> None:
    RESULTS_DIR.mkdir(exist_ok=True)
    with (RESULTS_DIR / f"{run_id}.jsonl").open("w") as file:
        for trial in trials:
            file.write(trial.model_dump_json() + "\n")
    print(f"run_id={run_id}")
    summary = summarize(trials, currency)
    print("\n".join(summary.lines()))
    commit = subprocess.run(
        ["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=True
    ).stdout.strip()
    row = {
        "run_id": run_id,
        "commit": commit,
        "trials": summary.trials,
        "rca_accuracy": format_metric(summary.rca_accuracy),
        "triage_actionable": format_metric(summary.triage_actionable_rate),
        "model_calls": format_metric(summary.mean_model_calls),
        "cost": f"{summary.mean_cost:.4g}",
        "currency": summary.currency,
        "triage_accuracy": format_metric(summary.triage_accuracy),
        "unnecessary_investigation_rate": format_metric(summary.unnecessary_investigation_rate),
    }
    with RESULTS_TABLE.open("a", newline="") as table:
        writer = csv.DictWriter(table, fieldnames=list(row), delimiter="\t", lineterminator="\n")
        if table.tell() == 0:
            writer.writeheader()
        writer.writerow(row)


def completed_trials(source: Path) -> list[Trial]:
    trials = []
    with source.open() as file:
        for index, line in enumerate(file, 1):
            try:
                trial = Trial.model_validate_json(line)
            except ValidationError as exc:
                raise ValueError(f"{source}:{index}: expected a current eval trial") from exc
            if trial.completed:
                if trial.report is None or "commands" not in trial.model_fields_set:
                    raise ValueError(f"{source}:{index}: missing report or command history")
                trials.append(trial)
    return trials
