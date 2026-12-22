import pytest


@pytest.fixture(autouse=True)
def set_test_application_environment(monkeypatch):
    monkeypatch.setenv("APP_ENV", "test")
