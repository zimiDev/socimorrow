import pytest

from app import create_app, lab, lifecycle
from app.config import Config


@pytest.fixture
def app(monkeypatch):
    for name in ("RATE_LIMIT_EXPENSIVE", "RATE_LIMIT_AUTH"):
        monkeypatch.setenv(name, "off")
    monkeypatch.delenv("SOCIMORROW_PROVIDER", raising=False)
    monkeypatch.setattr(Config, "ACCESS_USERNAME", "")
    monkeypatch.setattr(Config, "ACCESS_PASSWORD", "")
    yield create_app()
    lab.close_service(Config.LAB_DB_PATH)
    lifecycle.reset()
