from typing import Any

from langchain.agents.middleware import ShellToolMiddleware
from langchain_core.language_models import LanguageModelInput
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.runnables import Runnable
from pydantic import Field

from aiduty.core.alerts import AlertGroup
from aiduty.core.investigation import SHELL_TOOL, CauseCategory, Investigator

from .support import NO_WAIT, ScriptedChatModel, rate_limited_once, scripted, tool_call

CAUSE = {
    "component": "api-blue",
    "category": "misconfiguration",
    "description": "Deployment api-blue масштабирован до нуля.",
    "evidence": ["kubectl get deploy: api-blue 0/0"],
    "suggested_command": "kubectl -n shortener scale deploy api-blue --replicas=2",
}
REPORT = {"summary": "Редиректы не работают, нужно вернуть реплики API.", "causes": [CAUSE]}


def local_shell() -> ShellToolMiddleware:
    return ShellToolMiddleware(tool_name=SHELL_TOOL, shell_command=["bash"])


def shell_calls(investigation_messages: list) -> list[str]:
    return [
        call["args"]["command"]
        for message in investigation_messages
        for call in getattr(message, "tool_calls", [])
        if call["name"] == SHELL_TOOL
    ]


async def test_runs_commands_and_returns_report(firing_group: AlertGroup) -> None:
    model = scripted(
        [
            tool_call(SHELL_TOOL, "c1", command="echo api-blue 0/0"),
            tool_call("Report", "c2", **REPORT),
        ]
    )
    investigation = await Investigator(
        model, local_shell(), model_calls=5, retry=NO_WAIT
    ).investigate(firing_group, None, "thread")
    assert investigation.completed
    assert investigation.report.causes[0].category == CauseCategory.MISCONFIGURATION
    outputs = [m.content for m in investigation.messages if isinstance(m, ToolMessage)]
    assert any("api-blue 0/0" in str(output) for output in outputs)
    assert shell_calls(investigation.messages) == ["echo api-blue 0/0"]


async def test_stops_at_model_call_limit(firing_group: AlertGroup) -> None:
    model = scripted(
        [
            tool_call(SHELL_TOOL, "c1", command="true"),
            tool_call(SHELL_TOOL, "c2", command="true"),
        ]
    )
    investigation = await Investigator(
        model, local_shell(), model_calls=1, retry=NO_WAIT
    ).investigate(firing_group, None, "thread")
    assert not investigation.completed
    assert investigation.report.causes[0].category == CauseCategory.UNKNOWN
    assert shell_calls(investigation.messages) == ["true"]


class ToolRecordingModel(ScriptedChatModel):
    bound_tools: list[list[str]] = Field(default_factory=list)

    def bind_tools(self, tools: Any, **kwargs: Any) -> Runnable[LanguageModelInput, BaseMessage]:
        self.bound_tools.append([tool.name for tool in tools])
        return super().bind_tools(tools, **kwargs)


async def test_last_call_can_only_write_the_report(firing_group: AlertGroup) -> None:
    model = ToolRecordingModel(
        messages=iter(
            [tool_call(SHELL_TOOL, "c1", command="true"), tool_call("Report", "c2", **REPORT)]
        )
    )
    investigation = await Investigator(
        model, local_shell(), model_calls=2, retry=NO_WAIT
    ).investigate(firing_group, None, "thread")
    assert investigation.completed
    assert model.bound_tools == [[SHELL_TOOL, "Report"], ["Report"]]


async def test_asks_for_the_report_again_when_the_last_reply_has_none(
    firing_group: AlertGroup,
) -> None:
    model = scripted([AIMessage(content=""), tool_call("Report", "c1", **REPORT)])
    investigation = await Investigator(
        model, local_shell(), model_calls=1, retry=NO_WAIT
    ).investigate(firing_group, None, "thread")
    assert investigation.completed


async def test_retries_a_rate_limited_model_call(firing_group: AlertGroup) -> None:
    model = rate_limited_once([tool_call("Report", "c1", **REPORT)])
    investigation = await Investigator(
        model, local_shell(), model_calls=2, retry=NO_WAIT
    ).investigate(firing_group, None, "thread")
    assert investigation.completed
