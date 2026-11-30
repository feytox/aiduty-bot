import os
from pathlib import Path

from langchain.agents.middleware import HostExecutionPolicy, ShellToolMiddleware

from aiduty.config import AgentSettings
from aiduty.core.investigation import SHELL_TOOL

COMMAND_TIMEOUT_SECONDS = 30
MAX_OUTPUT_LINES = 200
MAX_OUTPUT_BYTES = 20_000
SHELL_DONE_MARKER = "__LC_SHELL_DONE__"
NEWLINE_BEFORE_DONE_MARKER = (
    f"trap '[[ $BASH_COMMAND == \"printf '\"'\"'{SHELL_DONE_MARKER}\"* ]] && echo' DEBUG"
)


def toolbox_shell(settings: AgentSettings) -> ShellToolMiddleware:
    return ShellToolMiddleware(
        tool_name=SHELL_TOOL,
        shell_command=[
            "kubectl",
            "--kubeconfig",
            str(settings.kubeconfig.resolve()),
            "exec",
            "-i",
            "-n",
            settings.toolbox_namespace,
            settings.toolbox_pod,
            "--",
            "bash",
        ],
        execution_policy=HostExecutionPolicy(
            command_timeout=COMMAND_TIMEOUT_SECONDS,
            max_output_lines=MAX_OUTPUT_LINES,
            max_output_bytes=MAX_OUTPUT_BYTES,
        ),
        startup_commands=[NEWLINE_BEFORE_DONE_MARKER],
        env={"PATH": os.environ.get("PATH", ""), "HOME": str(Path.home())},
        tool_description=(
            "Run one bash command in the read-only toolbox pod and get its output. "
            "The session persists between calls."
        ),
    )
