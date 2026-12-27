"""API additions used by the web UI, and the practical-threshold hypothesis rule."""

from app.lab import report
from app.lab.services import opinion_histogram

from .conftest import wait_runs
from .test_runs import small_experiment, start

OBJECTIVES = [{"metric": "mean_opinion", "direction": "maximize", "weight": 1}]


def test_preview_and_saved_population_carry_the_same_histogram(api, service):
    exp, _ = small_experiment(api)
    body = {"template": "employees", "size": 50, "seed": 3}
    preview = api.post("/populations/preview", body)["stats"]["opinion_histogram"]
    assert len(preview) == 20 and sum(preview) == 50
    saved = api.post(f"/experiments/{exp}/populations", body)
    assert saved["stats"]["opinion_histogram"] == preview
    # Populations stored before the histogram existed get it from the snapshot
    stats = {k: v for k, v in saved["stats"].items() if k != "opinion_histogram"}
    service.store.update("populations", {"id": saved["id"]}, {"stats": stats})
    assert api.get(f"/populations/{saved['id']}")["stats"]["opinion_histogram"] == preview


def test_histogram_includes_both_edges():
    counts = opinion_histogram([-1.0, -0.95, 0.0, 1.0])
    assert counts[0] == 2 and counts[10] == 1 and counts[19] == 1


def test_experiment_list_includes_counts(api):
    first, _ = small_experiment(api)
    second, _ = small_experiment(api)
    start(api, first)
    wait_runs(api, first)
    items = {e["id"]: e for e in api.get("/experiments")["items"]}
    assert items[first]["counts"] == {"runs": 1, "scenarios": 1, "reports": 0}
    assert items[second]["counts"] == {"runs": 0, "scenarios": 1, "reports": 0}
    assert api.get("/experiments?status=archived")["items"] == []


def test_tournaments_report_whether_they_are_outdated(api):
    exp, baseline = small_experiment(api, ticks=8, replicates=2)
    api.post(f"/experiments/{exp}/scenarios", {"name": "push", "interventions": [
        {"type": "shift_opinion", "tick": 1, "delta": 0.3}]})
    start(api, exp)
    wait_runs(api, exp)
    created = api.post(f"/experiments/{exp}/tournaments", {"objectives": OBJECTIVES})
    assert created["outdated"] is False
    assert api.get(f"/tournaments/{created['id']}")["outdated"] is False
    assert api.get(f"/experiments/{exp}/tournaments")["items"][0]["outdated"] is False
    api.patch(f"/scenarios/{baseline}", {"parameters": {"influence.mu": 0.4}})
    assert api.get(f"/tournaments/{created['id']}")["outdated"] is True
    listed = api.get(f"/experiments/{exp}/tournaments")["items"][0]
    assert listed["outdated"] is True and "result" not in listed


def test_meta_types_parameters(api):
    meta = api.get("/meta")
    assert meta["engine_version"] == "1.0.0"
    types = meta["parameter_types"]
    assert set(types) == set(meta["parameters"])
    assert types["feed.size"] == types["feed.window"] == "integer"
    assert types["influence.mu"] == "number" and types["influence.repulsion"] == "boolean"


def test_negligible_support_is_marked():
    def outcome(difference, minimum=0.0, metric="mean_opinion", baseline=0.0):
        effect = {"difference": difference, "ci95": [difference * 0.9, difference * 1.1]}
        return report.hypothesis_outcome(effect, "increase", minimum,
                                         report.practical_threshold(metric, baseline))

    assert outcome(0.001) == "supported (below practical threshold)"
    assert outcome(0.05) == "supported"
    assert outcome(0.001, minimum=0.0005) == "supported"  # the user's own bar wins
    assert outcome(3, metric="reach", baseline=200) == "supported (below practical threshold)"
    assert outcome(30, metric="reach", baseline=200) == "supported"
    decrease = {"difference": -0.001, "ci95": [-0.002, -0.0005]}
    assert report.hypothesis_outcome(decrease, "decrease", 0, 0.02) == report.WEAK_SUPPORT
