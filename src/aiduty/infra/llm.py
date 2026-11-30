from dataclasses import dataclass, field
from typing import Any, Literal

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, LLMResult
from langchain_openai import ChatOpenAI

from aiduty.config import AgentSettings
from aiduty.core.telemetry import Usage

ModelRole = Literal["cheap", "strong"]
MAX_REPLY_TOKENS = 4096


def create_model(settings: AgentSettings, role: ModelRole) -> BaseChatModel:
    name = settings.model_cheap if role == "cheap" else settings.model_strong
    return ChatOpenAI(
        model=name,
        api_key=settings.llm_api_key,
        base_url=settings.llm_base_url,
        timeout=settings.llm_timeout_seconds,
        max_tokens=MAX_REPLY_TOKENS,
        max_retries=2,
    )


def cost_rub(reply: AIMessage) -> float | None:
    cost = reply.response_metadata.get("token_usage", {}).get("cost_rub")
    return None if cost is None else float(cost)


@dataclass
class UsageMeter(BaseCallbackHandler):
    usage: Usage = field(default_factory=Usage)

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
            tokens.get("input_tokens", 0), tokens.get("output_tokens", 0), cost_rub(reply)
        )
