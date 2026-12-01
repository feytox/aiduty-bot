from dataclasses import dataclass

from langchain.agents.middleware import ModelRetryMiddleware
from langchain_core.exceptions import (
    ModelAPIError,
    ModelConnectionError,
    ModelRateLimitError,
    ModelTimeoutError,
)
from langchain_core.runnables import Runnable

TRANSIENT_MODEL_ERRORS = (
    ModelRateLimitError,
    ModelAPIError,
    ModelConnectionError,
    ModelTimeoutError,
)


@dataclass(frozen=True)
class RetryPolicy:
    retries: int
    max_delay: float = 60.0

    def middleware(self) -> ModelRetryMiddleware:
        return ModelRetryMiddleware(
            max_retries=self.retries,
            retry_on=TRANSIENT_MODEL_ERRORS,
            on_failure="error",
            max_delay=self.max_delay,
        )

    def wrap[I, O](self, runnable: Runnable[I, O]) -> Runnable[I, O]:
        return runnable.with_retry(
            retry_if_exception_type=TRANSIENT_MODEL_ERRORS,
            stop_after_attempt=self.retries + 1,
            exponential_jitter_params={"max": self.max_delay},
        )
