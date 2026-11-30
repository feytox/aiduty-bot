import asyncio
import logging
from collections.abc import Coroutine
from dataclasses import dataclass
from typing import Any, Protocol
from uuid import UUID

from langchain_core.runnables import RunnableConfig

from .alerts import AlertGroup
from .incidents import Incident, IncidentStore
from .investigation import Investigation, Investigator
from .llm import Usage
from .tracing import Tracing
from .triage import Triage, Triager, Verdict

log = logging.getLogger(__name__)

AUTO_INVESTIGATE_SEVERITY = "critical"
AUTO_INVESTIGATE_VERDICTS = {Verdict.QUICK_FIX, Verdict.NEEDS_HUMAN}


@dataclass(frozen=True)
class RunInfo:
    usage: Usage
    trace_url: str | None


class ChatPort(Protocol):
    async def announce(self, incident: Incident, run: RunInfo) -> str: ...

    async def investigation_started(self, incident: Incident) -> None: ...

    async def report(
        self, incident: Incident, investigation: Investigation, run: RunInfo
    ) -> None: ...

    async def investigation_failed(self, incident: Incident) -> None: ...

    async def resolved(self, incident: Incident) -> None: ...


class DutyDesk:
    def __init__(
        self,
        store: IncidentStore,
        triager: Triager,
        investigator: Investigator,
        chat: ChatPort,
        tracing: Tracing,
    ) -> None:
        self._store = store
        self._triager = triager
        self._investigator = investigator
        self._chat = chat
        self._tracing = tracing
        self._tasks: set[asyncio.Task[None]] = set()

    def submit(self, group: AlertGroup) -> None:
        self._spawn(self.handle(group))

    def request_investigation(self, incident_id: UUID) -> None:
        self._spawn(self.investigate(incident_id))

    async def handle(self, group: AlertGroup) -> None:
        if group.status == "resolved":
            await self._resolve(group)
            return
        incident, created = await self._store.record_firing(group)
        if not created:
            log.info("incident %s: notification for an open incident", incident.id)
            return
        incident = await self._triage(incident)
        if self._auto_investigate(incident):
            await self.investigate(incident.id)

    async def investigate(self, incident_id: UUID) -> None:
        incident = await self._store.start_investigation(incident_id)
        if incident is None:
            log.info("incident %s: investigation is already running", incident_id)
            return
        await self._chat.investigation_started(incident)
        try:
            with self._tracing.run("investigation", str(incident.id), [incident.title]) as traced:
                investigation = await self._investigator.investigate(
                    incident.group, incident.triage, f"{incident.id}:investigation", traced.config
                )
        except Exception:
            log.exception("incident %s: investigation failed", incident.id)
            await self._store.finish_investigation(incident.id, None)
            await self._chat.investigation_failed(incident)
            return
        await self._store.finish_investigation(incident.id, investigation.report)
        run = RunInfo(traced.usage, self._tracing.trace_url(traced.trace_id))
        log.info("incident %s: investigation %s", incident.id, run.usage.as_dict())
        await self._chat.report(incident, investigation, run)

    async def close(self) -> None:
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tracing.flush()

    async def _triage(self, incident: Incident) -> Incident:
        with self._tracing.run("triage", str(incident.id), [incident.title]) as traced:
            triage = await self._classify(incident, traced.config)
        if triage:
            await self._store.save_triage(incident.id, triage)
            incident = incident.model_copy(update={"triage": triage})
        run = RunInfo(traced.usage, self._tracing.trace_url(traced.trace_id))
        log.info("incident %s: triage %s %s", incident.id, triage, run.usage.as_dict())
        thread = await self._chat.announce(incident, run)
        await self._store.save_chat_thread(incident.id, thread)
        return incident.model_copy(update={"chat_thread": thread})

    async def _classify(self, incident: Incident, config: RunnableConfig) -> Triage | None:
        others = [
            item.as_open() for item in await self._store.open_incidents() if item.id != incident.id
        ]
        try:
            triage = await self._triager.classify(incident.group, others, config)
        except Exception:
            log.exception("incident %s: triage failed", incident.id)
            return None
        known = {item.id for item in others}
        if triage.verdict == Verdict.DUPLICATE and triage.duplicate_of not in known:
            return triage.model_copy(update={"verdict": Verdict.NEEDS_HUMAN})
        return triage

    async def _resolve(self, group: AlertGroup) -> None:
        incident = await self._store.resolve(group)
        if incident is None:
            log.info("resolved notification without an open incident: %s", group.group_key)
            return
        await self._chat.resolved(incident)

    @staticmethod
    def _auto_investigate(incident: Incident) -> bool:
        return (
            incident.group.severity == AUTO_INVESTIGATE_SEVERITY
            and incident.triage is not None
            and incident.triage.verdict in AUTO_INVESTIGATE_VERDICTS
        )

    def _spawn(self, job: Coroutine[Any, Any, None]) -> None:
        task = asyncio.create_task(self._logged(job))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    @staticmethod
    async def _logged(job: Coroutine[Any, Any, None]) -> None:
        try:
            await job
        except Exception:
            log.exception("background job failed")
