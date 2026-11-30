from datetime import datetime
from enum import StrEnum
from typing import Any, Protocol
from uuid import UUID, uuid4

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool
from pydantic import BaseModel

from .alerts import AlertGroup, Status
from .investigation import Report
from .triage import OpenIncident, Triage

SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS incidents (
        id uuid PRIMARY KEY,
        group_key text NOT NULL,
        status text NOT NULL,
        alert_group jsonb NOT NULL,
        triage jsonb,
        report jsonb,
        investigation text NOT NULL DEFAULT 'none',
        chat_thread text,
        created_at timestamptz NOT NULL DEFAULT now(),
        updated_at timestamptz NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE UNIQUE INDEX IF NOT EXISTS incidents_firing_group
        ON incidents (group_key) WHERE status = 'firing'
    """,
)


class InvestigationState(StrEnum):
    NONE = "none"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


class Incident(BaseModel):
    id: UUID
    status: Status
    group: AlertGroup
    triage: Triage | None = None
    report: Report | None = None
    investigation: InvestigationState = InvestigationState.NONE
    chat_thread: str | None = None
    created_at: datetime | None = None

    @property
    def title(self) -> str:
        return self.group.title

    def as_open(self) -> OpenIncident:
        return OpenIncident(
            id=str(self.id),
            title=self.title,
            summary=self.triage.summary if self.triage else "",
        )


class IncidentStore(Protocol):
    async def record_firing(self, group: AlertGroup) -> tuple[Incident, bool]: ...

    async def resolve(self, group: AlertGroup) -> Incident | None: ...

    async def get(self, incident_id: UUID) -> Incident | None: ...

    async def open_incidents(self) -> list[Incident]: ...

    async def save_triage(self, incident_id: UUID, triage: Triage) -> None: ...

    async def save_chat_thread(self, incident_id: UUID, thread: str) -> None: ...

    async def start_investigation(self, incident_id: UUID) -> Incident | None: ...

    async def finish_investigation(self, incident_id: UUID, report: Report | None) -> None: ...


def _incident(row: dict[str, Any]) -> Incident:
    return Incident(
        id=row["id"],
        status=row["status"],
        group=AlertGroup.model_validate(row["alert_group"]),
        triage=row["triage"],
        report=row["report"],
        investigation=row["investigation"],
        chat_thread=row["chat_thread"],
        created_at=row["created_at"],
    )


def _json(model: BaseModel) -> Jsonb:
    return Jsonb(model.model_dump(mode="json", by_alias=True))


class PostgresIncidentStore:
    def __init__(self, pool: AsyncConnectionPool) -> None:
        self._pool = pool

    async def setup(self) -> None:
        async with self._pool.connection() as conn, conn.transaction():
            for statement in SCHEMA:
                await conn.execute(statement)

    async def record_firing(self, group: AlertGroup) -> tuple[Incident, bool]:
        row = await self._fetch(
            """
            INSERT INTO incidents (id, group_key, status, alert_group)
            VALUES (%s, %s, 'firing', %s)
            ON CONFLICT (group_key) WHERE status = 'firing'
            DO UPDATE SET alert_group = EXCLUDED.alert_group, updated_at = now()
            RETURNING *, (xmax = 0) AS created
            """,
            (uuid4(), group.group_key, _json(group)),
        )
        assert row is not None
        return _incident(row), row["created"]

    async def resolve(self, group: AlertGroup) -> Incident | None:
        row = await self._fetch(
            """
            UPDATE incidents SET status = 'resolved', alert_group = %s, updated_at = now()
            WHERE group_key = %s AND status = 'firing'
            RETURNING *
            """,
            (_json(group), group.group_key),
        )
        return _incident(row) if row else None

    async def get(self, incident_id: UUID) -> Incident | None:
        row = await self._fetch("SELECT * FROM incidents WHERE id = %s", (incident_id,))
        return _incident(row) if row else None

    async def open_incidents(self) -> list[Incident]:
        async with self._pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
            await cur.execute("SELECT * FROM incidents WHERE status = 'firing' ORDER BY created_at")
            return [_incident(row) for row in await cur.fetchall()]

    async def save_triage(self, incident_id: UUID, triage: Triage) -> None:
        await self._execute(
            "UPDATE incidents SET triage = %s, updated_at = now() WHERE id = %s",
            (_json(triage), incident_id),
        )

    async def save_chat_thread(self, incident_id: UUID, thread: str) -> None:
        await self._execute(
            "UPDATE incidents SET chat_thread = %s, updated_at = now() WHERE id = %s",
            (thread, incident_id),
        )

    async def start_investigation(self, incident_id: UUID) -> Incident | None:
        row = await self._fetch(
            """
            UPDATE incidents SET investigation = 'running', updated_at = now()
            WHERE id = %s AND investigation <> 'running'
            RETURNING *
            """,
            (incident_id,),
        )
        return _incident(row) if row else None

    async def finish_investigation(self, incident_id: UUID, report: Report | None) -> None:
        state = InvestigationState.DONE if report else InvestigationState.FAILED
        await self._execute(
            "UPDATE incidents SET investigation = %s, report = %s, updated_at = now() "
            "WHERE id = %s",
            (state.value, _json(report) if report else None, incident_id),
        )

    async def _fetch(self, query: str, params: tuple[Any, ...]) -> dict[str, Any] | None:
        async with self._pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
            await cur.execute(query, params)
            return await cur.fetchone()

    async def _execute(self, query: str, params: tuple[Any, ...]) -> None:
        async with self._pool.connection() as conn:
            await conn.execute(query, params)
