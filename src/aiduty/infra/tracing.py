from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.runnables import RunnableConfig
from langfuse import Langfuse, propagate_attributes
from langfuse.langchain import CallbackHandler

from aiduty.config import AgentSettings
from aiduty.core.telemetry import Usage

from .llm import UsageMeter


@dataclass
class TracedRun:
    name: str
    meter: UsageMeter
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
    currency: str
    client: Langfuse | None = None
    public_key: str = ""
    internal_url: str = ""
    public_url: str = ""

    @contextmanager
    def run(self, name: str, session_id: str, tags: list[str]) -> Iterator[TracedRun]:
        meter = UsageMeter(self.currency)
        if self.client is None:
            yield TracedRun(name, meter)
            return
        with propagate_attributes(session_id=session_id, trace_name=name, tags=tags):
            yield TracedRun(name, meter, CallbackHandler(public_key=self.public_key))

    def trace_url(self, trace_id: str | None) -> str | None:
        if self.client is None or not trace_id:
            return None
        url = self.client.get_trace_url(trace_id=trace_id)
        if url and self.internal_url and self.public_url:
            return url.replace(self.internal_url, self.public_url, 1)
        return url

    def score(self, trace_id: str | None, name: str, value: bool, comment: str = "") -> None:
        if self.client and trace_id:
            self.client.create_score(
                name=name,
                value=float(value),
                trace_id=trace_id,
                data_type="BOOLEAN",
                comment=comment,
            )

    def flush(self) -> None:
        if self.client:
            self.client.flush()


def tracing_from(settings: AgentSettings) -> Tracing:
    if not (settings.langfuse_public_key and settings.langfuse_secret_key):
        return Tracing(settings.llm_cost_currency)
    client = Langfuse(
        public_key=settings.langfuse_public_key,
        secret_key=settings.langfuse_secret_key.get_secret_value(),
        base_url=settings.langfuse_base_url,
    )
    return Tracing(
        settings.llm_cost_currency,
        client,
        settings.langfuse_public_key,
        settings.langfuse_base_url,
        settings.langfuse_public_url,
    )
