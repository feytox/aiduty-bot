from datetime import timedelta

from aiduty.core.alerts import AlertGroup

from .support import alertmanager_payload


def test_parses_alertmanager_webhook(firing_group: AlertGroup) -> None:
    assert firing_group.group_key == '{}:{alertname="ProbeFailing"}'
    assert firing_group.title == "ProbeFailing"
    assert firing_group.severity == "critical"
    assert [alert.fingerprint for alert in firing_group.firing] == ["5a1b2c3d4e5f6a7b"]


def test_severity_takes_the_worst_alert() -> None:
    payload = alertmanager_payload(severity="warning")
    critical = {**payload["alerts"][0], "labels": {"alertname": "Other", "severity": "critical"}}
    payload["alerts"].append(critical)
    payload["commonLabels"] = {}
    assert AlertGroup.model_validate(payload).severity == "critical"


def test_group_continues_while_an_alert_keeps_its_start(firing_group: AlertGroup) -> None:
    [alert] = firing_group.alerts
    other = alert.model_copy(update={"fingerprint": "other"})
    grown = firing_group.model_copy(update={"alerts": [alert, other]})
    later = alert.model_copy(update={"starts_at": alert.starts_at + timedelta(hours=1)})
    restarted = firing_group.model_copy(update={"alerts": [later]})
    assert grown.continues(firing_group)
    assert not restarted.continues(firing_group)


def test_describe_lists_labels_and_annotations(firing_group: AlertGroup) -> None:
    text = firing_group.describe()
    assert "job=blackbox-redirect" in text
    assert "description: Успешных проверок за 2 минуты: 0%" in text
