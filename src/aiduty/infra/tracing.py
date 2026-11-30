from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.runnables import RunnableConfig
from langfuse import get_client, propagate_attributes
from langfuse.langchain import CallbackHandler

from aiduty.config import AgentSettings
from aiduty.core.telemetry import Usage

from .llm import UsageMeter


@dataclass
class TracedRun:
    name: str
    meter: UsageMeter = field(default_factory=UsageMeter)
    handler: CallbackHandler | None = None

    @property
    def usage(self) -> Usage:
        return self.meter.usage

    @property
    def config(self) -> RunnableConfig:
        callbacks: list[BaseCallbackHandler] = [self.meter]
        if self.handler:
            callbacks.append(self.handler)
        return {"run_name": self.name, "callbacks": callbacks}

    @property
    def trace_id(self) -> str | None:
        return self.handler.last_trace_id if self.handler else None


@dataclass(frozen=True)
class Tracing:
    enabled: bool
    internal_url: str = ""
    public_url: str = ""

    @contextmanager
    def run(self, name: str, session_id: str, tags: list[str]) -> Iterator[TracedRun]:
        if not self.enabled:
            yield TracedRun(name)
            return
        with propagate_attributes(session_id=session_id, trace_name=name, tags=tags):
            yield TracedRun(name, handler=CallbackHandler())

    def trace_url(self, trace_id: str | None) -> str | None:
        if not (self.enabled and trace_id):
            return None
        url = get_client().get_trace_url(trace_id=trace_id)
        if url and self.internal_url and self.public_url:
            return url.replace(self.internal_url, self.public_url, 1)
        return url

    def score(self, trace_id: str | None, name: str, value: bool, comment: str = "") -> None:
        if self.enabled and trace_id:
            get_client().create_score(
                name=name,
                value=float(value),
                trace_id=trace_id,
                data_type="BOOLEAN",
                comment=comment,
            )

    def flush(self) -> None:
        if self.enabled:
            get_client().flush()


def tracing_from(settings: AgentSettings) -> Tracing:
    return Tracing(
        enabled=bool(settings.langfuse_public_key),
        internal_url=settings.langfuse_base_url,
        public_url=settings.langfuse_public_url,
    )
