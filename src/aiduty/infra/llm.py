from typing import Any

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, LLMResult
from langchain_openai import ChatOpenAI

from aiduty.config import ModelSettings
from aiduty.core.telemetry import Usage

MAX_REPLY_TOKENS = 4096


def create_model(
    settings: ModelSettings, name: str, *, max_tokens: int = MAX_REPLY_TOKENS
) -> BaseChatModel:
    return ChatOpenAI(
        model=name,
        api_key=settings.llm_api_key,
        base_url=settings.llm_base_url,
        timeout=settings.llm_timeout_seconds,
        max_tokens=max_tokens,
    )


def provider_cost(reply: AIMessage) -> float | None:
    cost = reply.response_metadata.get("token_usage", {}).get("cost")
    return None if cost is None else float(cost)


class UsageMeter(BaseCallbackHandler):
    def __init__(self, currency: str) -> None:
        self.usage = Usage(currency)

    def on_llm_end(self, response: LLMResult, **kwargs: Any) -> None:
        for generations in response.generations:
            for generation in generations:
                if isinstance(generation, ChatGeneration) and isinstance(
                    generation.message, AIMessage
                ):
                    self._record(generation.message)

    def _record(self, reply: AIMessage) -> None:
        tokens = reply.usage_metadata or {}
        self.usage.add(
            tokens.get("input_tokens", 0), tokens.get("output_tokens", 0), provider_cost(reply)
        )
