from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

Status = Literal["firing", "resolved"]
SEVERITY_ORDER = ("critical", "warning", "info")


class _Camel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class Alert(_Camel):
    status: Status
    labels: dict[str, str]
    annotations: dict[str, str] = Field(default_factory=dict)
    starts_at: datetime
    ends_at: datetime | None = None
    generator_url: str = Field(default="", alias="generatorURL")
    fingerprint: str = ""

    @property
    def name(self) -> str:
        return self.labels.get("alertname", "unknown")

    @property
    def severity(self) -> str:
        return self.labels.get("severity", "unknown")


class AlertGroup(_Camel):
    status: Status
    receiver: str = ""
    group_key: str
    group_labels: dict[str, str] = Field(default_factory=dict)
    common_labels: dict[str, str] = Field(default_factory=dict)
    common_annotations: dict[str, str] = Field(default_factory=dict)
    alerts: list[Alert]

    @property
    def firing(self) -> list[Alert]:
        return [alert for alert in self.alerts if alert.status == "firing"]

    @property
    def title(self) -> str:
        name = self.common_labels.get("alertname") or self.group_labels.get("alertname")
        return name or ", ".join(sorted({alert.name for alert in self.alerts}))

    @property
    def severity(self) -> str:
        severities = {alert.severity for alert in self.alerts}
        return next((name for name in SEVERITY_ORDER if name in severities), "unknown")

    def continues(self, previous: "AlertGroup") -> bool:
        started = {(alert.fingerprint, alert.starts_at) for alert in previous.firing}
        return any((alert.fingerprint, alert.starts_at) in started for alert in self.firing)

    def describe(self) -> str:
        lines = [f"Alert group {self.title} ({self.status}, severity {self.severity})"]
        for alert in self.alerts:
            labels = ", ".join(f"{key}={value}" for key, value in sorted(alert.labels.items()))
            lines.append(f"- [{alert.status}] since {alert.starts_at.isoformat()}: {labels}")
            lines.extend(f"  {key}: {value}" for key, value in sorted(alert.annotations.items()))
        return "\n".join(lines)
