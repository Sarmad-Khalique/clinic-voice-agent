"""Shared-secret auth between the agent and the API (TOOLS_API_KEY as a Bearer token)."""

import pytest
from fastapi.testclient import TestClient

from clinic_api.config import Settings, get_settings
from clinic_api.main import create_app

KEY = "test-tools-key"


@pytest.fixture
def secured(api_app):
    api_app.dependency_overrides[get_settings] = lambda: Settings(_env_file=None, tools_api_key=KEY)
    with TestClient(api_app) as client:
        yield client


def test_request_without_key_is_rejected(secured):
    response = secured.get("/providers")

    assert response.status_code == 401
    assert response.json() == {"detail": "unauthorized"}


def test_request_with_wrong_key_is_rejected(secured):
    response = secured.get("/providers", headers={"Authorization": "Bearer nope"})

    assert response.status_code == 401


def test_request_with_key_is_allowed(secured):
    response = secured.get("/providers", headers={"Authorization": f"Bearer {KEY}"})

    assert response.status_code == 200


def test_health_stays_open_for_the_platform_health_check(secured):
    assert secured.get("/health").status_code == 200


def test_no_key_configured_means_open_for_local_development(client):
    assert client.get("/providers").status_code == 200


def test_production_refuses_to_start_without_a_key():
    with pytest.raises(RuntimeError, match="TOOLS_API_KEY"):
        create_app(Settings(_env_file=None, app_env="production"))


def test_production_starts_with_a_key():
    create_app(Settings(_env_file=None, app_env="production", tools_api_key=KEY))
