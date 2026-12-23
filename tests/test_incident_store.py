import os
from collections.abc import AsyncIterator

import pytest
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool

from aiduty.core.alerts import AlertGroup
from aiduty.core.incidents import InvestigationState
from aiduty.core.investigation import Report
from aiduty.core.triage import Triage, Verdict
from aiduty.infra.postgres import PostgresIncidentStore

from .support import alertmanager_payload
from .test_investigation import CAUSE, REPORT

DATABASE_URL = os.getenv("TEST_DATABASE_URL")

pytestmark = pytest.mark.skipif(not DATABASE_URL, reason="TEST_DATABASE_URL is not set")


@pytest.fixture
async def store() -> AsyncIterator[PostgresIncidentStore]:
    assert DATABASE_URL
    kwargs = {"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row}
    async with AsyncConnectionPool(DATABASE_URL, kwargs=kwargs) as pool:
        store = PostgresIncidentStore(pool)
        await store.setup()
        async with pool.connection() as conn:
            await conn.execute("TRUNCATE incidents")
        yield store


def group(status: str = "firing") -> AlertGroup:
    return AlertGroup.model_validate(alertmanager_payload(status))


async def test_one_open_incident_per_group(store: PostgresIncidentStore) -> None:
    first, created = await store.record_firing(group())
    again, created_again = await store.record_firing(group())
    assert created and not created_again
    assert again.id == first.id
    assert [item.id for item in await store.open_incidents()] == [first.id]


async def test_resolved_group_starts_a_new_incident(store: PostgresIncidentStore) -> None:
    first, _ = await store.record_firing(group())
    resolved = await store.resolve(group("resolved"))
    assert resolved is not None and resolved.status == "resolved"
    second, created = await store.record_firing(group())
    assert created and second.id != first.id


async def test_finds_the_firing_incident_of_a_group(store: PostgresIncidentStore) -> None:
    incident, _ = await store.record_firing(group())
    found = await store.firing(incident.group.group_key)
    assert found is not None and found.id == incident.id
    await store.resolve(group("resolved"))
    assert await store.firing(incident.group.group_key) is None


async def test_saves_triage_thread_and_report(store: PostgresIncidentStore) -> None:
    incident, _ = await store.record_firing(group())
    await store.save_triage(incident.id, Triage(verdict=Verdict.NOISE, summary="s", reason="r"))
    await store.save_chat_thread(incident.id, "42")
    assert await store.start_investigation(incident.id) is not None
    assert await store.start_investigation(incident.id) is None
    await store.finish_investigation(incident.id, Report.model_validate(REPORT))
    assert await store.start_investigation(incident.id) is None
    saved = await store.get(incident.id)
    assert saved is not None
    assert saved.triage is not None and saved.triage.verdict == Verdict.NOISE
    assert saved.chat_thread == "42"
    assert saved.investigation == InvestigationState.DONE
    assert saved.report is not None and saved.report.causes[0].component == "api-blue"
    assert saved.group.title == "ProbeFailing"


async def test_setup_upgrades_single_cause_reports(store: PostgresIncidentStore) -> None:
    incident, _ = await store.record_firing(group())
    single_cause = {
        "component": CAUSE["component"],
        "cause_category": CAUSE["category"],
        "summary": CAUSE["description"],
        "evidence": CAUSE["evidence"],
        "suggested_command": CAUSE["suggested_command"],
    }
    async with store._pool.connection() as conn:
        await conn.execute("UPDATE incidents SET report = %s", (Jsonb(single_cause),))
    await store.setup()
    await store.setup()
    saved = await store.get(incident.id)
    assert saved is not None and saved.report is not None
    assert saved.report.model_dump() == {"summary": CAUSE["description"], "causes": [CAUSE]}


async def test_retry_only_while_alert_is_firing(store: PostgresIncidentStore) -> None:
    incident, _ = await store.record_firing(group())
    assert await store.start_investigation(incident.id) is not None
    await store.finish_investigation(incident.id, None)
    assert await store.start_investigation(incident.id) is not None
    await store.finish_investigation(incident.id, None)
    await store.resolve(group("resolved"))
    assert await store.start_investigation(incident.id) is None
