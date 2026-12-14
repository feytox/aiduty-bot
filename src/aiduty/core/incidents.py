from datetime import datetime
from enum import StrEnum
from typing import Protocol
from uuid import UUID

from pydantic import BaseModel

from .alerts import AlertGroup, Status
from .investigation import Report
from .triage import OpenIncident, Triage, Verdict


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

    @property
    def auto_investigate(self) -> bool:
        return self.group.severity == "critical" and (
            self.triage is None or self.triage.verdict in {Verdict.QUICK_FIX, Verdict.NEEDS_HUMAN}
        )

    def as_open(self) -> OpenIncident:
        return OpenIncident(
            id=str(self.id),
            title=self.title,
            summary=self.triage.summary if self.triage else "",
        )


class IncidentStore(Protocol):
    async def record_firing(self, group: AlertGroup) -> tuple[Incident, bool]: ...

    async def resolve(self, group: AlertGroup) -> Incident | None: ...

    async def firing(self, group_key: str) -> Incident | None: ...

    async def get(self, incident_id: UUID) -> Incident | None: ...

    async def open_incidents(self) -> list[Incident]: ...

    async def save_triage(self, incident_id: UUID, triage: Triage) -> None: ...

    async def save_chat_thread(self, incident_id: UUID, thread: str) -> None: ...

    async def start_investigation(self, incident_id: UUID) -> Incident | None: ...

    async def finish_investigation(self, incident_id: UUID, report: Report | None) -> None: ...
