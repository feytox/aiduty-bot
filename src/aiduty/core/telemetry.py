from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Any, Protocol

from langchain_core.runnables import RunnableConfig


@dataclass
class Usage:
    currency: str
    model_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost: float = 0.0
    unpriced_calls: int = 0

    def add(self, input_tokens: int, output_tokens: int, cost: float | None) -> None:
        self.model_calls += 1
        self.input_tokens += input_tokens
        self.output_tokens += output_tokens
        if cost is None:
            self.unpriced_calls += 1
        else:
            self.cost += cost

    def as_dict(self) -> dict[str, Any]:
        return {
            "model_calls": self.model_calls,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cost": round(self.cost, 4),
            "currency": self.currency,
            "unpriced_calls": self.unpriced_calls,
        }


@dataclass(frozen=True)
class RunInfo:
    usage: Usage
    trace_url: str | None


class TracedRun(Protocol):
    @property
    def config(self) -> RunnableConfig: ...

    @property
    def usage(self) -> Usage: ...

    @property
    def trace_id(self) -> str | None: ...


class Tracer(Protocol):
    def run(
        self, name: str, session_id: str, tags: list[str]
    ) -> AbstractContextManager[TracedRun]: ...

    def trace_url(self, trace_id: str | None) -> str | None: ...

    def flush(self) -> None: ...
