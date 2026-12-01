from aiduty.core.alerts import AlertGroup
from aiduty.core.triage import OpenIncident, Triager, Verdict, render_request

from .support import NO_WAIT, rate_limited_once, scripted, tool_call


async def test_classifies_with_structured_output(firing_group: AlertGroup) -> None:
    model = scripted(
        [tool_call("Triage", "t1", verdict="needs_human", summary="Редиректы падают", reason="r")]
    )
    triage = await Triager(model, NO_WAIT).classify(firing_group, [])
    assert triage.verdict == Verdict.NEEDS_HUMAN
    assert triage.summary == "Редиректы падают"


async def test_retries_a_rate_limited_call(firing_group: AlertGroup) -> None:
    model = rate_limited_once([tool_call("Triage", "t1", verdict="noise", summary="s", reason="r")])
    triage = await Triager(model, NO_WAIT).classify(firing_group, [])
    assert triage.verdict == Verdict.NOISE


def test_request_lists_open_incidents(firing_group: AlertGroup) -> None:
    text = render_request(firing_group, [OpenIncident("abc", "LinkCreateErrors", "БД отклоняет")])
    assert "- abc: LinkCreateErrors. БД отклоняет" in text
    assert render_request(firing_group, []).endswith("Open incidents:\n- none")
