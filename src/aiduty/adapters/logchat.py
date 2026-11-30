import logging

from aiduty.core.incidents import Incident
from aiduty.core.investigation import Investigation
from aiduty.core.telemetry import RunInfo

log = logging.getLogger(__name__)


class LogChat:
    async def announce(self, incident: Incident, run: RunInfo) -> str:
        log.info("incident %s %s: %s", incident.id, incident.title, incident.triage)
        return str(incident.id)

    async def investigation_started(self, incident: Incident) -> None:
        log.info("incident %s: investigation started", incident.id)

    async def report(self, incident: Incident, investigation: Investigation, run: RunInfo) -> None:
        log.info("incident %s: %s trace %s", incident.id, investigation.report, run.trace_url)

    async def investigation_failed(self, incident: Incident) -> None:
        log.info("incident %s: investigation failed", incident.id)

    async def resolved(self, incident: Incident) -> None:
        log.info("incident %s: resolved", incident.id)
