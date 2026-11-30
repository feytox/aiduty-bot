import pytest

from aiduty.core.alerts import AlertGroup

from .support import alertmanager_payload


@pytest.fixture
def firing_group() -> AlertGroup:
    return AlertGroup.model_validate(alertmanager_payload())
