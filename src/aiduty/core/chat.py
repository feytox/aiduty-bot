from typing import Protocol

from .incidents import Incident
from .investigation import Investigation
from .telemetry import RunInfo


class ChatPort(Protocol):
    async def announce(self, incident: Incident, run: RunInfo) -> str: ...

    async def investigation_started(self, incident: Incident) -> None: ...

    async def report(
        self, incident: Incident, investigation: Investigation, run: RunInfo
    ) -> None: ...

    async def investigation_failed(self, incident: Incident) -> None: ...

    async def resolved(self, incident: Incident) -> None: ...
