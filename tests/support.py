from collections.abc import Iterable
from typing import Any

from langchain_core.exceptions import ModelRateLimitError
from langchain_core.language_models import LanguageModelInput
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatResult
from langchain_core.runnables import Runnable

from aiduty.core.retries import RetryPolicy

NO_WAIT = RetryPolicy(retries=1, max_delay=0)


class ScriptedChatModel(GenericFakeChatModel):
    def bind_tools(self, tools: Any, **kwargs: Any) -> Runnable[LanguageModelInput, BaseMessage]:
        return self.bind(tools=tools, **kwargs)


class RateLimitedOnceChatModel(ScriptedChatModel):
    limited: bool = True

    def _generate(self, *args: Any, **kwargs: Any) -> ChatResult:
        if self.limited:
            self.limited = False
            raise ModelRateLimitError("429 Too Many Requests")
        return super()._generate(*args, **kwargs)


def scripted(replies: Iterable[AIMessage]) -> ScriptedChatModel:
    return ScriptedChatModel(messages=iter(list(replies)))


def rate_limited_once(replies: Iterable[AIMessage]) -> ScriptedChatModel:
    return RateLimitedOnceChatModel(messages=iter(list(replies)))


def tool_call(name: str, call_id: str, **args: Any) -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": call_id}])


def alertmanager_payload(status: str = "firing", severity: str = "critical") -> dict[str, Any]:
    labels = {"alertname": "ProbeFailing", "severity": severity, "job": "blackbox-redirect"}
    return {
        "version": "4",
        "groupKey": '{}:{alertname="ProbeFailing"}',
        "truncatedAlerts": 0,
        "status": status,
        "receiver": "agent",
        "groupLabels": {"alertname": "ProbeFailing"},
        "commonLabels": labels,
        "commonAnnotations": {"summary": "Больше половины проверок редиректа падают"},
        "externalURL": "http://alertmanager:9093",
        "alerts": [
            {
                "status": status,
                "labels": labels,
                "annotations": {
                    "summary": "Больше половины проверок редиректа падают",
                    "description": "Успешных проверок за 2 минуты: 0%",
                },
                "startsAt": "2026-11-30T10:00:00Z",
                "endsAt": "0001-01-01T00:00:00Z",
                "generatorURL": "http://vmalert/alert",
                "fingerprint": "5a1b2c3d4e5f6a7b",
            }
        ],
    }
