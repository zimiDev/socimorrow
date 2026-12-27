"""Regression tests for the code-scanning alerts on the legacy modules."""
import os

import pytest

from app import create_app
from app.api import simulation as simulation_api
from app.config import Config
from app.models.task import TaskManager
from app.services.oasis_profile_generator import OasisAgentProfile, OasisProfileGenerator
from app.services.report_agent import ReportManager
from app.services.simulation_manager import SimulationManager
from app.services.simulation_runner import SimulationRunner, SimulationStopPending
from app.utils.errors import PublicError
from app.utils.ids import InvalidIdError, safe_join

LEAK = "secret detail at /srv/private/file.py"
SIM = "sim_0123456789ab"
REPORT = "report_0123456789ab"


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(Config, "ACCESS_USERNAME", "")
    monkeypatch.setattr(Config, "ACCESS_PASSWORD", "")
    app = create_app()
    app.config["TESTING"] = True
    return app.test_client()


@pytest.mark.parametrize("part", ["..", "../x", "a/../../x", "/etc/passwd", "."])
def test_safe_join_refuses_escapes(tmp_path, part):
    base = tmp_path / "base"
    base.mkdir()
    with pytest.raises(InvalidIdError):
        safe_join(str(base), part)


def test_safe_join_refuses_symlink_escape(tmp_path):
    base = tmp_path / "base"
    base.mkdir()
    (tmp_path / "outside").write_text("x")
    os.symlink(tmp_path / "outside", base / "link")
    with pytest.raises(InvalidIdError):
        safe_join(str(base), "link")


@pytest.mark.parametrize("url", [
    "/api/report/../section/1",
    "/api/report/%2E%2E/section/1",
    f"/api/simulation/{SIM}/posts?platform=../../x",
    f"/api/simulation/{SIM}/comments?platform=../../x",
    "/api/simulation/%2E%2E/posts",
    "/api/simulation/script/..%2F..%2Fapp%2Fconfig.py/download",
    "/api/simulation/script/%2E%2E/download",
    "/api/graph/task/%2E%2E",
])
def test_traversal_requests_are_refused(client, url):
    response = client.get(url)
    assert response.status_code in (400, 404), url


def test_path_sinks_refuse_escaping_names(client, isolated_uploads):
    (isolated_uploads / "keep.json").write_text("{}")
    for bad in ("..", "../keep"):
        with pytest.raises(InvalidIdError):
            ReportManager._get_section_path(bad, 1)
        assert ReportManager.get_report(bad) is None
        assert ReportManager.delete_report(bad) is False
    assert TaskManager()._load("../keep.json") is None
    assert (isolated_uploads / "keep.json").exists()


def test_symlinked_section_is_refused_with_400(client, isolated_uploads, tmp_path):
    outside = tmp_path / "outside.md"
    outside.write_text(LEAK)
    folder = isolated_uploads / "reports" / REPORT
    folder.mkdir(parents=True)
    os.symlink(outside, folder / "section_01.md")
    response = client.get(f"/api/report/{REPORT}/section/1")
    assert response.status_code == 400
    assert LEAK not in response.get_data(as_text=True)


@pytest.mark.parametrize("target,method,url,body,status", [
    ((SimulationManager, "get_profiles"), "get", f"/api/simulation/{SIM}/profiles", None, 404),
    ((SimulationRunner, "stop_simulation"), "post", "/api/simulation/stop",
     {"simulation_id": SIM}, 400),
    ((SimulationRunner, "check_env_alive"), "post", "/api/simulation/interview",
     {"simulation_id": SIM, "agent_id": 0, "prompt": "hi"}, 400),
    ((SimulationRunner, "check_env_alive"), "post", "/api/simulation/interview/all",
     {"simulation_id": SIM, "prompt": "hi"}, 400),
])
def test_unexpected_value_error_text_is_not_returned(
        client, monkeypatch, target, method, url, body, status):
    def boom(*args, **kwargs):
        raise ValueError(LEAK)

    monkeypatch.setattr(*target, boom)
    response = getattr(client, method)(url, **({"json": body} if body else {}))
    assert response.status_code == status
    assert LEAK not in response.get_data(as_text=True)
    assert response.json["error"] == "Invalid request; see server logs"


def test_our_own_messages_are_still_returned(client, monkeypatch):
    def refuse(*args, **kwargs):
        raise PublicError("Simulation is not running")

    monkeypatch.setattr(SimulationRunner, "stop_simulation", refuse)
    response = client.post("/api/simulation/stop", json={"simulation_id": SIM})
    assert response.json["error"] == "Simulation is not running"

    def pending(*args, **kwargs):
        raise SimulationStopPending("still draining")

    monkeypatch.setattr(SimulationRunner, "stop_simulation", pending)
    response = client.post("/api/simulation/stop", json={"simulation_id": SIM})
    assert (response.status_code, response.json["error"]) == (202, "still draining")


def test_interview_timeout_hides_exception_text(client, monkeypatch):
    def slow(*args, **kwargs):
        raise TimeoutError(LEAK)

    monkeypatch.setattr(SimulationRunner, "check_env_alive", lambda *_: True)
    monkeypatch.setattr(SimulationRunner, "interview_all_agents", slow)
    response = client.post("/api/simulation/interview/all",
                           json={"simulation_id": SIM, "prompt": "hi", "timeout": 30})
    assert response.status_code == 504
    assert LEAK not in response.get_data(as_text=True)
    assert "30" in response.json["error"]


def test_value_error_helper_hides_foreign_text(client):
    with client.application.app_context():
        response, status = simulation_api._value_error_response(ValueError(LEAK), 404)
    assert status == 404 and LEAK not in response.get_data(as_text=True)


def test_persona_attributes_are_not_printed(capsys):
    profile = OasisAgentProfile(
        user_id=1, user_name="u", name="n", bio="PRIVATE-BIO", persona="PRIVATE-PERSONA",
        age=41, gender="PRIVATE-GENDER", country="PRIVATE-COUNTRY",
    )
    OasisProfileGenerator._print_generated_profile(None, "Entity", "Person", profile)
    output = capsys.readouterr().out
    assert "Entity" in output and "PRIVATE" not in output
