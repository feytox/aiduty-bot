from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from aiduty.adapters.http import router
from aiduty.core.alerts import AlertGroup

from .support import alertmanager_payload

TOKEN = "test-token"

app = FastAPI()
app.include_router(router)


class SubmittedGroups(list[AlertGroup]):
    def submit(self, group: AlertGroup) -> None:
        self.append(group)


@pytest.fixture
def submitted() -> Iterator[SubmittedGroups]:
    groups = SubmittedGroups()
    app.state.token = TOKEN
    app.state.desk = groups
    yield groups
    del app.state.token, app.state.desk


def test_accepts_alertmanager_webhook(submitted: SubmittedGroups) -> None:
    response = TestClient(app).post(
        "/alerts", json=alertmanager_payload(), headers={"Authorization": f"Bearer {TOKEN}"}
    )
    assert response.status_code == 202
    assert [group.title for group in submitted] == ["ProbeFailing"]


@pytest.mark.parametrize("header", [{}, {"Authorization": "Bearer wrong"}])
def test_rejects_webhook_without_token(submitted: SubmittedGroups, header: dict) -> None:
    response = TestClient(app).post("/alerts", json=alertmanager_payload(), headers=header)
    assert response.status_code == 401
    assert submitted == []


def test_rejects_malformed_payload(submitted: SubmittedGroups) -> None:
    response = TestClient(app).post(
        "/alerts", json={"status": "firing"}, headers={"Authorization": f"Bearer {TOKEN}"}
    )
    assert response.status_code == 422
