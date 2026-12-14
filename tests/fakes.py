from dataclasses import dataclass, field
from uuid import UUID, uuid4

from aiduty.core.alerts import AlertGroup
from aiduty.core.incidents import Incident, InvestigationState
from aiduty.core.investigation import Investigation, Report
from aiduty.core.telemetry import RunInfo
from aiduty.core.triage import Triage


class MemoryIncidentStore:
    def __init__(self) -> None:
        self.incidents: dict[UUID, Incident] = {}

    async def record_firing(self, group: AlertGroup) -> tuple[Incident, bool]:
        current = await self.firing(group.group_key)
        if current:
            self.incidents[current.id] = current.model_copy(update={"group": group})
            return self.incidents[current.id], False
        incident = Incident(id=uuid4(), status="firing", group=group)
        self.incidents[incident.id] = incident
        return incident, True

    async def resolve(self, group: AlertGroup) -> Incident | None:
        current = await self.firing(group.group_key)
        if current is None:
            return None
        return self._update(current.id, status="resolved", group=group)

    async def firing(self, group_key: str) -> Incident | None:
        return next(
            (
                item
                for item in self.incidents.values()
                if item.group.group_key == group_key and item.status == "firing"
            ),
            None,
        )

    async def get(self, incident_id: UUID) -> Incident | None:
        return self.incidents.get(incident_id)

    async def open_incidents(self) -> list[Incident]:
        return [item for item in self.incidents.values() if item.status == "firing"]

    async def save_triage(self, incident_id: UUID, triage: Triage) -> None:
        self._update(incident_id, triage=triage)

    async def save_chat_thread(self, incident_id: UUID, thread: str) -> None:
        self._update(incident_id, chat_thread=thread)

    async def start_investigation(self, incident_id: UUID) -> Incident | None:
        incident = self.incidents.get(incident_id)
        if incident is None or incident.status != "firing":
            return None
        if incident.investigation not in {InvestigationState.NONE, InvestigationState.FAILED}:
            return None
        return self._update(incident_id, investigation=InvestigationState.RUNNING)

    async def finish_investigation(self, incident_id: UUID, report: Report | None) -> None:
        state = InvestigationState.DONE if report else InvestigationState.FAILED
        self._update(incident_id, investigation=state, report=report)

    def _update(self, incident_id: UUID, **changes: object) -> Incident:
        self.incidents[incident_id] = self.incidents[incident_id].model_copy(update=changes)
        return self.incidents[incident_id]


@dataclass
class RecordingChat:
    events: list[tuple[str, Incident]] = field(default_factory=list)
    reports: list[Investigation] = field(default_factory=list)

    async def announce(self, incident: Incident, run: RunInfo) -> str:
        self.events.append(("announce", incident))
        return f"topic-{len(self.events)}"

    async def investigation_started(self, incident: Incident) -> None:
        self.events.append(("started", incident))

    async def report(self, incident: Incident, investigation: Investigation, run: RunInfo) -> None:
        self.events.append(("report", incident))
        self.reports.append(investigation)

    async def investigation_failed(self, incident: Incident) -> None:
        self.events.append(("failed", incident))

    async def resolved(self, incident: Incident) -> None:
        self.events.append(("resolved", incident))

    @property
    def kinds(self) -> list[str]:
        return [kind for kind, _ in self.events]
