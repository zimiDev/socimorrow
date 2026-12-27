"""Regression tests for docs/audit/external-review.md (EXT-04, 06 to 09)."""

from app.lab import analytics, report
from app.lab.report import NO_VARIATION

from .conftest import small_experiment, wait_runs


def test_intervals_are_estimates_and_equal_replicates_are_flagged():
    flat = analytics.describe([0.5, 0.5, 0.5])
    assert flat["no_variation"] and flat["ci_kind"] == "estimate"
    assert not analytics.describe([0.4, 0.5])["no_variation"]
    assert not analytics.describe([0.5])["no_variation"]
    assert report._ci(flat["ci95"]) == NO_VARIATION


def test_results_carry_the_flags_and_the_effect_size_caveat(api):
    exp, _ = small_experiment(api, size=20, ticks=4, replicates=2)
    api.post(f"/experiments/{exp}/scenarios", {"name": "same"})
    api.post(f"/experiments/{exp}/runs")
    wait_runs(api, exp)
    compare = api.get(f"/experiments/{exp}/compare")
    other = next(s for s in compare["scenarios"] if not s["baseline"])
    assert other["effects_vs_baseline"]["mean_opinion"]["no_variation"]  # identical scenarios
    for stats in other["metrics"].values():
        assert stats["ci_kind"] == "estimate"
    assert other["execution"]["wall_seconds_per_run"]["ci_kind"] == "estimate"
    created = api.post(f"/experiments/{exp}/reports")
    assert created["content"]["method"]["effect_size"] == analytics.G_CAVEAT
    assert analytics.G_CAVEAT in created["markdown"]
    assert "(mean: observed, 95% CI: estimate)" in created["markdown"]
    assert NO_VARIATION in created["markdown"]
    csv = api.raw.get(f"/api/lab/experiments/{exp}/compare?format=csv").get_data(as_text=True)
    assert "ci_kind" in csv.splitlines()[0] and "no_variation" in csv.splitlines()[0]


def test_oversized_seed_names_the_allowed_range(api):
    workspace = api.post("/workspaces", {"name": "ws"})
    message = api.post("/experiments", {
        "workspace_id": workspace["id"], "title": "t", "research_question": "q?",
        "decision_objective": "o", "base_seed": 123456789012345678901234567890}, expect=400)
    assert message == f"body.base_seed: integer out of range; allowed 0 to {2**31}"


def test_meta_offers_the_source(app, api):
    assert api.get("/meta")["source_url"] == "https://github.com/zimiDev/socimorrow"
    app.config["SOURCE_URL"] = "https://example.org/fork"
    assert api.get("/meta")["source_url"] == "https://example.org/fork"
