"""Authentication, host/origin checks, rate limits and safe defaults."""

import threading
import time

import pytest

from app import create_app, security
from app.config import Config
from app.runtime import bind_error


@pytest.fixture
def protected(app, monkeypatch):
    monkeypatch.setattr(Config, "ACCESS_USERNAME", "operator")
    monkeypatch.setattr(Config, "ACCESS_PASSWORD", "correct horse")
    monkeypatch.setenv("RATE_LIMIT_AUTH", "10/60")
    return create_app()


def test_every_lab_route_requires_the_login(protected):
    client = protected.test_client()
    rules = [r for r in protected.url_map.iter_rules() if r.rule.startswith("/api/lab")]
    assert len(rules) > 30
    for rule in rules:
        url = rule.rule
        for name in rule.arguments:
            url = url.replace(f"<{name}>", "x")
        for method in rule.methods - {"HEAD", "OPTIONS"}:
            assert client.open(url, method=method).status_code == 401, (method, url)


def test_parallel_password_guesses_are_limited(protected, monkeypatch):
    real = security.hmac.compare_digest
    monkeypatch.setattr(security.hmac, "compare_digest",
                        lambda a, b: (time.sleep(0.01), real(a, b))[1])
    codes = []

    def guess():
        response = protected.test_client().get("/api/lab/meta", auth=("operator", "wrong"))
        codes.append(response.status_code)

    threads = [threading.Thread(target=guess) for _ in range(30)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert codes.count(401) == 10 and codes.count(429) == 20


def test_foreign_host_and_origin_are_refused(api):
    assert api.raw.get("/api/lab/meta", headers={"Host": "rebound.example"}).status_code == 403
    for origin in ("https://evil.example", "null"):
        response = api.raw.post("/api/lab/workspaces", json={"name": "x"}, headers={"Origin": origin})
        assert response.status_code == 403


def test_wildcard_cors_is_rejected(monkeypatch):
    monkeypatch.setattr(Config, "ALLOWED_ORIGINS", ("*",))
    with pytest.raises(ValueError):
        create_app()


@pytest.mark.parametrize("host", ["0.0.0.0", "::", "", "192.168.1.10", "example.com"])
def test_dev_server_refuses_to_listen_without_a_login(host, monkeypatch):
    monkeypatch.delenv("SOCIMORROW_ALLOW_UNAUTHENTICATED", raising=False)
    assert "without a login" in bind_error(host, authenticated=False, debug=False)
    assert bind_error(host, authenticated=True, debug=False) is None
    assert "FLASK_DEBUG" in bind_error(host, authenticated=True, debug=True)
    monkeypatch.setenv("SOCIMORROW_ALLOW_UNAUTHENTICATED", "true")
    assert bind_error(host, authenticated=False, debug=False) is None
    assert bind_error(host, authenticated=False, debug=True)


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "::1", "[::1]"])
def test_dev_server_stays_open_on_loopback(host):
    assert bind_error(host, authenticated=False, debug=True) is None


def test_run_py_applies_the_bind_guard(monkeypatch):
    import run

    monkeypatch.setenv("FLASK_HOST", "0.0.0.0")
    monkeypatch.delenv("SOCIMORROW_ALLOW_UNAUTHENTICATED", raising=False)
    monkeypatch.setattr(Config, "ACCESS_USERNAME", "")
    monkeypatch.setattr(Config, "ACCESS_PASSWORD", "")
    monkeypatch.setattr(run, "create_app",
                        lambda: type("App", (), {"run": lambda self, **kw: pytest.fail("started")})())
    with pytest.raises(SystemExit, match="without a login"):
        run.main()


def test_production_server_requires_a_login(monkeypatch):
    import serve

    monkeypatch.setattr(Config, "ACCESS_USERNAME", "")
    monkeypatch.setattr(Config, "ACCESS_PASSWORD", "")
    monkeypatch.setenv("SOCIMORROW_ALLOW_UNAUTHENTICATED", "true")  # no override here
    with pytest.raises(SystemExit, match="requires SOCIMORROW_USERNAME"):
        serve.main()
