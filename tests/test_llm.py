from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, LLMResult

from aiduty.infra.llm import UsageMeter


def reply(token_usage: dict[str, float]) -> AIMessage:
    return AIMessage(
        content="",
        response_metadata={"token_usage": token_usage},
        usage_metadata={"input_tokens": 90, "output_tokens": 10, "total_tokens": 100},
    )


def test_meter_sums_provider_cost_and_counts_unpriced_calls() -> None:
    meter = UsageMeter("USD")
    replies = [reply({"cost": 0.002}), reply({"cost": 0.001}), reply({})]
    meter.on_llm_end(LLMResult(generations=[[ChatGeneration(message=r)] for r in replies]))
    assert meter.usage.as_dict() == {
        "model_calls": 3,
        "input_tokens": 270,
        "output_tokens": 30,
        "cost": 0.003,
        "currency": "USD",
        "unpriced_calls": 1,
    }
