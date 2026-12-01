from langchain.agents.middleware import HostExecutionPolicy, ShellToolMiddleware
from langchain_core.messages import ToolMessage

from aiduty.core.alerts import AlertGroup
from aiduty.core.investigation import SHELL_TOOL, Investigator
from aiduty.infra.toolbox import NEWLINE_BEFORE_DONE_MARKER

from .support import NO_WAIT, scripted, tool_call
from .test_investigation import REPORT


async def test_output_without_trailing_newline_does_not_hang(firing_group: AlertGroup) -> None:
    shell = ShellToolMiddleware(
        tool_name=SHELL_TOOL,
        shell_command=["bash"],
        startup_commands=[NEWLINE_BEFORE_DONE_MARKER],
        execution_policy=HostExecutionPolicy(command_timeout=3),
    )
    model = scripted(
        [
            tool_call(SHELL_TOOL, "c1", command='printf \'{"status":"ok"}\'; false'),
            tool_call("Report", "c2", **REPORT),
        ]
    )
    investigation = await Investigator(model, shell, model_calls=3, retry=NO_WAIT).investigate(
        firing_group, None, "thread"
    )
    [output] = [
        m for m in investigation.messages if isinstance(m, ToolMessage) and m.name == SHELL_TOOL
    ]
    assert output.content == '{"status":"ok"}\n\nExit code: 1'
