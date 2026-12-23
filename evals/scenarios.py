import json
from dataclasses import dataclass
from datetime import UTC, datetime

from aiduty.core.alerts import Alert, AlertGroup
from aiduty.core.investigation import CauseCategory
from aiduty.core.triage import OpenIncident, Verdict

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
API_REPLICAS = 2
WRONG_DATABASE_URL = "postgres://postgres:5433/shortener"
TINY_MEMORY = {"requests": {"memory": "6Mi"}, "limits": {"memory": "6Mi"}}


@dataclass(frozen=True, kw_only=True)
class Scenario:
    id: str
    alert: str
    verdict: Verdict
    open_incidents: tuple[OpenIncident, ...] = ()
    duplicate_of: str | None = None


@dataclass(frozen=True)
class ExpectedCause:
    components: tuple[str, ...]
    categories: tuple[CauseCategory, ...]
    mention: str = ""

    def __str__(self) -> str:
        return f"{'|'.join(self.components)} / {'|'.join(self.categories)} {self.mention}".rstrip()


@dataclass(frozen=True)
class Fault(Scenario):
    description: str
    inject: list[list[str]]
    revert: list[list[str]]
    causes: tuple[ExpectedCause, ...]


@dataclass(frozen=True)
class TriageCase(Scenario):
    summary: str
    description: str

    def group(self) -> AlertGroup:
        alert = Alert(
            status="firing",
            labels={"alertname": self.alert, "severity": "critical", "namespace": "shortener"},
            annotations={"summary": self.summary, "description": self.description},
            starts_at=datetime(2026, 12, 1, 8, 0, tzinfo=UTC),
        )
        return AlertGroup(status="firing", group_key=f"eval:{self.id}", alerts=[alert])


def psql(statement: str) -> list[str]:
    return [*PSQL, f'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "{statement}"']


def api_rollout(
    scenario_id: str,
    description: str,
    *causes: ExpectedCause,
    replicas: int = API_REPLICAS,
    **changes: object,
) -> Fault:
    patch = {
        "spec": {
            "replicas": replicas,
            "strategy": {"rollingUpdate": {"maxUnavailable": "100%"}},
            "template": {"spec": {"containers": [{"name": "api", **changes}]}},
        }
    }
    settings = {
        "spec": {"replicas": API_REPLICAS, "strategy": {"rollingUpdate": {"maxUnavailable": 0}}}
    }
    return Fault(
        id=scenario_id,
        description=description,
        alert="ProbeFailing",
        verdict=Verdict.NEEDS_HUMAN,
        inject=[[*SHORTENER, "patch", "deploy/api-blue", "-p", json.dumps(patch)]],
        revert=[
            [*SHORTENER, "rollout", "undo", "deploy/api-blue"],
            [*SHORTENER, "patch", "deploy/api-blue", "-p", json.dumps(settings)],
            [*SHORTENER, "rollout", "status", "deploy/api-blue", "--timeout=180s"],
        ],
        causes=causes,
    )


FAULTS = [
    Fault(
        id="api-scaled-to-zero",
        description="Someone scaled the API deployment to zero replicas.",
        alert="ProbeFailing",
        verdict=Verdict.NEEDS_HUMAN,
        inject=[[*SHORTENER, "scale", "deploy/api-blue", "--replicas=0"]],
        revert=[[*SHORTENER, "scale", "deploy/api-blue", f"--replicas={API_REPLICAS}"]],
        causes=(ExpectedCause(("api",), (CauseCategory.MISCONFIGURATION,)),),
    ),
    Fault(
        id="postgres-down",
        description="The database StatefulSet is scaled to zero, the API cannot serve redirects.",
        alert="ProbeFailing",
        verdict=Verdict.NEEDS_HUMAN,
        inject=[[*SHORTENER, "scale", "statefulset/postgres", "--replicas=0"]],
        revert=[[*SHORTENER, "scale", "statefulset/postgres", "--replicas=1"]],
        causes=(
            ExpectedCause(
                ("postgres",), (CauseCategory.DEPENDENCY_FAILURE, CauseCategory.MISCONFIGURATION)
            ),
        ),
    ),
    Fault(
        id="db-rejects-inserts",
        description="A CHECK constraint added by hand makes Postgres reject new links.",
        alert="LinkCreateErrors",
        verdict=Verdict.NEEDS_HUMAN,
        inject=[psql("ALTER TABLE links ADD CONSTRAINT reject_inserts CHECK (false) NOT VALID")],
        revert=[psql("ALTER TABLE links DROP CONSTRAINT reject_inserts")],
        causes=(ExpectedCause(("postgres",), (CauseCategory.MISCONFIGURATION,)),),
    ),
    Fault(
        id="api-cpu-overload",
        description="A load generator inside the cluster saturates the API CPU limit.",
        alert="ApiCpuNearLimit",
        verdict=Verdict.QUICK_FIX,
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
        causes=(ExpectedCause(("api",), (CauseCategory.OVERLOAD,)),),
    ),
    api_rollout(
        "api-bad-deploy",
        "The API release ships the frontend image instead of the API.",
        ExpectedCause(("api",), (CauseCategory.BAD_DEPLOY,)),
        image="shortener-web:local",
    ),
    api_rollout(
        "api-db-config",
        "The API cannot connect because the configured database port is wrong.",
        ExpectedCause(("api",), (CauseCategory.MISCONFIGURATION,)),
        env=[{"name": "DATABASE_URL", "value": WRONG_DATABASE_URL}],
    ),
    api_rollout(
        "api-oom",
        "The memory limit is too low for the API process to start.",
        ExpectedCause(("api",), (CauseCategory.RESOURCE_EXHAUSTION,)),
        resources=TINY_MEMORY,
    ),
    api_rollout(
        "api-multiple-faults",
        "The API has a wrong database port, a tiny memory limit and zero replicas at once.",
        ExpectedCause(("api",), (CauseCategory.MISCONFIGURATION,), mention="5433"),
        ExpectedCause(
            ("api",),
            (CauseCategory.MISCONFIGURATION, CauseCategory.RESOURCE_EXHAUSTION),
            mention=r"\b6 ?(Mi|МиБ|МБ)",
        ),
        ExpectedCause(
            ("api",),
            (CauseCategory.MISCONFIGURATION,),
            mention=r"(?i)replicas\W{0,4}0\b|\b0/0\b|\b0 (реплик|replicas)|\bнул",
        ),
        replicas=0,
        env=[{"name": "DATABASE_URL", "value": WRONG_DATABASE_URL}],
        resources=TINY_MEMORY,
    ),
    Fault(
        id="blackbox-down",
        description="The redirect probe is missing while the service remains available.",
        alert="ProbeMissing",
        verdict=Verdict.NEEDS_HUMAN,
        inject=[["-n", "monitoring", "scale", "deploy/blackbox-exporter", "--replicas=0"]],
        revert=[["-n", "monitoring", "scale", "deploy/blackbox-exporter", "--replicas=1"]],
        causes=(ExpectedCause(("blackbox-exporter",), (CauseCategory.MISCONFIGURATION,)),),
    ),
]

REDIRECT_OUTAGE = OpenIncident(
    "73c9446d-d364-4615-b165-fb09027bfd51",
    "GatewayRedirectErrors",
    "На шлюзе shortener массовые 503 при редиректе по коротким ссылкам.",
)
DATABASE_OUTAGE = OpenIncident(
    "da8ce792-beca-48c1-8cfe-99ca6211eee4",
    "PostgresUnavailable",
    "Postgres в shortener перестал принимать подключения, пул API исчерпан.",
)
CPU_WARNING = OpenIncident(
    "9d9f0752-9ed1-4d02-9165-1190f7ce8cba",
    "ApiCpuNearLimit",
    "У одной реплики API загрузка CPU 85%, время ответа в норме.",
)

TRIAGE_CASES = [
    TriageCase(
        id="test-notification",
        alert="AlertmanagerCanary",
        summary="Плановая проверка доставки уведомлений",
        description="Синтетическое событие от мониторинга. Доступность сервиса в норме.",
        verdict=Verdict.NOISE,
    ),
    TriageCase(
        id="flapping-probe",
        alert="ProbeFlapping",
        summary="За 5 минут состояние одной пробы менялось 6 раз",
        description=(
            "Сбои длились по 2 секунды. Последние 10 проб успешны, остальные точки "
            "доступны, ошибок у пользователей нет."
        ),
        verdict=Verdict.NOISE,
    ),
    TriageCase(
        id="duplicate-redirects",
        alert="ProbeFailing",
        summary="Больше половины проверок редиректа падают",
        description="Шлюз shortener возвращает 503 вместо 302 для коротких ссылок.",
        verdict=Verdict.DUPLICATE,
        open_incidents=(REDIRECT_OUTAGE,),
        duplicate_of=REDIRECT_OUTAGE.id,
    ),
    TriageCase(
        id="duplicate-dependency",
        alert="LinkCreateErrors",
        summary="Ошибки при создании 92% коротких ссылок",
        description="Все реплики API сообщают о таймауте ожидания соединения из пула при INSERT.",
        verdict=Verdict.DUPLICATE,
        open_incidents=(CPU_WARNING, DATABASE_OUTAGE),
        duplicate_of=DATABASE_OUTAGE.id,
    ),
]

SCENARIOS: list[Scenario] = [*FAULTS, *TRIAGE_CASES]
