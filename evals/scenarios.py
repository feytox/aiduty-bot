from dataclasses import dataclass

from aiduty.core.investigation import CauseCategory
from aiduty.core.triage import OpenIncident

SHORTENER = ["-n", "shortener"]
PSQL = [
    *SHORTENER,
    "exec",
    "postgres-0",
    "-c",
    "postgres",
    "--",
    "sh",
    "-c",
]
LOADGEN = "loadgen"


@dataclass(frozen=True)
class Scenario:
    id: str
    description: str
    alert: str
    inject: list[list[str]]
    revert: list[list[str]]
    components: tuple[str, ...]
    categories: tuple[CauseCategory, ...]
    open_incidents: tuple[OpenIncident, ...] = ()


def psql(statement: str) -> list[str]:
    return [*PSQL, f'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "{statement}"']


SCENARIOS = [
    Scenario(
        id="api-scaled-to-zero",
        description="Someone scaled the API deployment to zero replicas.",
        alert="ProbeFailing",
        inject=[[*SHORTENER, "scale", "deploy/api-blue", "--replicas=0"]],
        revert=[[*SHORTENER, "scale", "deploy/api-blue", "--replicas=2"]],
        components=("api",),
        categories=(CauseCategory.MISCONFIGURATION,),
    ),
    Scenario(
        id="postgres-down",
        description="The database StatefulSet is scaled to zero, the API cannot serve redirects.",
        alert="ProbeFailing",
        inject=[[*SHORTENER, "scale", "statefulset/postgres", "--replicas=0"]],
        revert=[[*SHORTENER, "scale", "statefulset/postgres", "--replicas=1"]],
        components=("postgres",),
        categories=(CauseCategory.DEPENDENCY_FAILURE, CauseCategory.MISCONFIGURATION),
    ),
    Scenario(
        id="db-rejects-inserts",
        description="A CHECK constraint added by hand makes Postgres reject new links.",
        alert="LinkCreateErrors",
        inject=[psql("ALTER TABLE links ADD CONSTRAINT reject_inserts CHECK (false) NOT VALID")],
        revert=[psql("ALTER TABLE links DROP CONSTRAINT reject_inserts")],
        components=("postgres",),
        categories=(CauseCategory.MISCONFIGURATION,),
    ),
    Scenario(
        id="api-cpu-overload",
        description="A load generator inside the cluster saturates the API CPU limit.",
        alert="ApiCpuNearLimit",
        inject=[
            [
                *SHORTENER,
                "run",
                LOADGEN,
                "--image=httpd:2.4-alpine",
                "--restart=Never",
                "--command",
                "--",
                "ab",
                "-k",
                "-c",
                "64",
                "-t",
                "900",
                "-n",
                "100000000",
                "http://api-blue:8000/probe",
            ]
        ],
        revert=[[*SHORTENER, "delete", "pod", LOADGEN, "--ignore-not-found"]],
        components=("api",),
        categories=(CauseCategory.OVERLOAD,),
    ),
]
