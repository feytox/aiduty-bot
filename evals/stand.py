import asyncio
import subprocess
import sys
import time
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from datetime import UTC, datetime
from pathlib import Path

import httpx

from aiduty.core.alerts import Alert, AlertGroup

from .scenarios import Fault

CONTEXT = "aiduty"
VMALERT_URL = "http://192.168.59.2:30880"
GATEWAY_URL = "http://192.168.59.2:30080"
TRAFFIC_SCRIPT = Path(__file__).parent.parent / "stand" / "scripts" / "traffic.py"
POLL_SECONDS = 10
ALERT_TIMEOUT_SECONDS = 900
QUIET_TIMEOUT_SECONDS = 600


def kubectl(args: list[str]) -> None:
    subprocess.run(["kubectl", "--context", CONTEXT, *args], check=True)


def firing_alerts(name: str) -> list[dict]:
    response = httpx.get(f"{VMALERT_URL}/api/v1/alerts", timeout=10)
    response.raise_for_status()
    alerts = response.json()["data"]["alerts"]
    return [alert for alert in alerts if alert["name"] == name and alert["state"] == "firing"]


def wait_for_alert(name: str, timeout_seconds: float) -> list[dict]:
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        if alerts := firing_alerts(name):
            return alerts
        time.sleep(POLL_SECONDS)
    raise TimeoutError(f"{name} did not fire within {timeout_seconds:.0f} s")


def wait_until_quiet(timeout_seconds: float = QUIET_TIMEOUT_SECONDS) -> None:
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        response = httpx.get(f"{VMALERT_URL}/api/v1/alerts", timeout=10)
        response.raise_for_status()
        if not response.json()["data"]["alerts"]:
            return
        time.sleep(POLL_SECONDS)
    raise TimeoutError(f"alerts are still active after {timeout_seconds:.0f} s")


def alert_group(scenario: Fault, alerts: list[dict]) -> AlertGroup:
    return AlertGroup(
        status="firing",
        receiver="eval",
        group_key=f"eval:{scenario.id}",
        group_labels={"alertname": scenario.alert},
        alerts=[
            Alert(
                status="firing",
                labels={"alertname": alert["name"], **alert["labels"]},
                annotations=alert["annotations"],
                starts_at=datetime.fromisoformat(alert["activeAt"]).astimezone(UTC),
            )
            for alert in alerts
        ],
    )


@asynccontextmanager
async def fault(scenario: Fault) -> AsyncIterator[AlertGroup]:
    print(f"{scenario.id}: waiting for a quiet stand", flush=True)
    await asyncio.to_thread(wait_until_quiet)
    for args in scenario.inject:
        kubectl(args)
    try:
        print(f"{scenario.id}: fault injected, waiting for {scenario.alert}", flush=True)
        alerts = await asyncio.to_thread(wait_for_alert, scenario.alert, ALERT_TIMEOUT_SECONDS)
        yield alert_group(scenario, alerts)
    finally:
        for args in scenario.revert:
            kubectl(args)


@contextmanager
def traffic() -> Iterator[None]:
    process = subprocess.Popen(
        [sys.executable, str(TRAFFIC_SCRIPT), GATEWAY_URL],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        yield
    finally:
        process.terminate()
        process.wait(timeout=10)
