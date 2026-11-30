from dataclasses import dataclass, field
from typing import Any, Literal

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, LLMResult
from langchain_openai import ChatOpenAI

from .config import AgentSettings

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


@dataclass
class Usage:
    model_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_rub: float = 0.0
    unpriced_calls: int = 0

    def add(self, reply: AIMessage) -> None:
        self.model_calls += 1
        tokens = reply.usage_metadata or {}
        self.input_tokens += tokens.get("input_tokens", 0)
        self.output_tokens += tokens.get("output_tokens", 0)
        cost = reply.response_metadata.get("token_usage", {}).get("cost_rub")
        if cost is None:
            self.unpriced_calls += 1
        else:
            self.cost_rub += float(cost)

    def as_dict(self) -> dict[str, Any]:
        return {
            "model_calls": self.model_calls,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cost_rub": round(self.cost_rub, 4),
            "unpriced_calls": self.unpriced_calls,
        }


@dataclass
class UsageMeter(BaseCallbackHandler):
    usage: Usage = field(default_factory=Usage)

    def on_llm_end(self, response: LLMResult, **kwargs: Any) -> None:
        for generations in response.generations:
            for generation in generations:
                if isinstance(generation, ChatGeneration) and isinstance(
                    generation.message, AIMessage
                ):
                    self.usage.add(generation.message)
