# Regenerates frontend/tests/fixtures/engine_parity.json from the Python engine.
# Run from backend/: uv run python ../frontend/tests/fixtures/gen_engine_parity.py > ../frontend/tests/fixtures/engine_parity.json
import json, sys
sys.path.insert(0, ".")
from app.engine import PopulationEngine, SimulationEngine

def run(name, pop, seed, ticks, interventions, config):
    population = PopulationEngine().build(pop, seed)
    r = SimulationEngine(population, {"ticks": ticks, **config}, seed=seed, interventions=interventions).run_sync()
    f = r.series[-1]
    return {"name": name, "population": pop, "seed": seed, "ticks": ticks, "config": config, "interventions": interventions,
            "expected": {
                "edges": population.network.edge_count,
                "initial_opinions": [a.opinion for a in population.agents][:5],
                "final": {k: f[k] for k in ("mean_opinion", "median_opinion", "variance", "bimodality_coefficient", "consensus", "opinion_histogram", "diffusion_depth")},
                "posts_by_tick": [x["posts"] for x in r.series],
                "totals": {k: r.summary["totals"][k] for k in ("posts", "replies", "endorsements", "reach")},
                "active_by_tick": [x["active_agents"] for x in r.series],
                "mean_by_tick": [x["mean_opinion"] for x in r.series],
            }}

groups = [{"name": "keen", "share": 0.4, "opinion": {"type": "normal", "mean": 0.4, "std": 0.2}},
          {"name": "wary", "share": 0.6, "opinion": {"type": "normal", "mean": -0.3, "std": 0.3}}]
cases = [run("defaults", {"size": 50}, 7, 12, [], {})]
iv = [{"type": "inject_post", "tick": 2, "stance": 0.7, "target": {"fraction": 0.45}},
      {"type": "shift_opinion", "tick": 4, "delta": 0.15, "target": {"group": "wary", "fraction": 0.5}},
      {"type": "set_activity", "tick": 6, "multiplier": 1.5, "target": {"group": "keen"}},
      {"type": "exposure_boost", "tick": 7, "stance": 0.6, "duration": 4, "extra_slots": 2}]
for net in ("small_world", "random", "scale_free", "groups"):
    cases.append(run("interventions-" + net, {"size": 80, "groups": groups, "network": {"type": net}}, 11, 24, iv,
                     {"influence": {"repulsion": True, "rejection_threshold": 0.9}}))
json.dump({"generator": "backend/app/engine (CPython %d.%d)" % sys.version_info[:2], "cases": cases}, sys.stdout, indent=1)
