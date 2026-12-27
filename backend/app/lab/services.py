"""Application services for the Decision Lab. No Flask here; errors are ``LabError``."""

from __future__ import annotations

import hashlib
import itertools
import logging
import sqlite3
import uuid
from statistics import fmean, pstdev

import numpy as np

from ..engine import ENGINE_VERSION, PopulationEngine, Scenario, parameter_sweep
from ..engine.events import canonical_json
from ..lifecycle import is_shutting_down
from ..providers import ProviderError, build_provider
from . import analytics, models, templates, tournament
from . import report as reporting
from .models import COMPARABLE_METRICS, LabError, LabSettings
from .runs import ACTIVE, OFFLINE_LLM_MESSAGE, RunManager, final_outcomes, load_population
from .store import SQLiteStore

DEFAULT_BOOTSTRAP = 1000
# The bins of the population histogram: equal width over [-1, 1], upper edge included.
HISTOGRAM_BINS = 20

logger = logging.getLogger("socimorrow.lab")


def digest(value) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def opinion_histogram(opinions) -> list[int]:
    return [int(n) for n in np.histogram(opinions, bins=HISTOGRAM_BINS, range=(-1.0, 1.0))[0]]


def population_stats(population) -> dict:
    agents = population.agents
    opinions = [a.opinion for a in agents]
    groups: dict = {}
    demographics: dict = {}
    for agent in agents:
        groups.setdefault(agent.group, []).append(agent.opinion)
        for key, value in agent.demographics.items():
            counts = demographics.setdefault(key, {})
            counts[value] = counts.get(value, 0) + 1
    degrees = [len(row) for row in population.network.followers]
    return {
        "synthetic": True, "kind": "observed", "size": len(agents),
        "groups": {name: {"count": len(v), "mean_opinion": fmean(v)} for name, v in groups.items()},
        "opinion": {"mean": fmean(opinions), "sd": pstdev(opinions),
                    "share_support": sum(o > 0.2 for o in opinions) / len(opinions),
                    "share_oppose": sum(o < -0.2 for o in opinions) / len(opinions)},
        "opinion_histogram": opinion_histogram(opinions),
        "traits": {t: {"mean": fmean(a.traits[t] for a in agents)} for t in agents[0].traits},
        "network": {"edges": population.network.edge_count, "mean_followers": fmean(degrees),
                    "max_followers": max(degrees)},
        "demographics": demographics,
    }


class LabService:
    def __init__(self, settings: LabSettings, provider_factory=build_provider) -> None:
        self.settings = settings
        self.provider_factory = provider_factory
        self.store = SQLiteStore(settings.db_path)
        self.runs = RunManager(self.store, settings, provider_factory, self.refresh_status)

    def close(self) -> None:
        self.runs.stop()
        self.store.close()

    # ---------------------------------------------------------------- generic

    def _get(self, table: str, row_id: str, label: str) -> dict:
        row = self.store.get(table, row_id)
        if row is None:
            raise LabError(f"{label} not found", 404)
        return row

    def page(self, table: str, filters: dict, offset: int, limit: int, **kwargs) -> dict:
        return {"items": self.store.find(table, filters, offset=offset, limit=limit, **kwargs),
                "total": self.store.count(table, filters), "offset": offset, "limit": limit}

    def _writable(self, experiment_id: str) -> dict:
        experiment = self._get("experiments", experiment_id, "Experiment")
        if experiment["status"] == "archived":
            raise LabError("the experiment is archived; resume it first", 409)
        return experiment

    def _touch(self, experiment: dict) -> None:
        self.store.update("experiments", {"id": experiment["id"]},
                          {"version": experiment["version"] + 1, "updated_at": models.now()})
        self.refresh_status(experiment["id"])

    def refresh_status(self, experiment_id: str) -> None:
        experiment = self.store.get("experiments", experiment_id)
        if experiment is None or experiment["status"] == "archived":
            return
        count = lambda *s: self.store.count("runs", {"experiment_id": experiment_id, "status": list(s)})  # noqa: E731
        if count(*ACTIVE):
            status = "running"
        elif count("completed") and not count("paused"):
            status = "completed"
        elif experiment["population_id"] and self.store.count(
                "scenarios", {"experiment_id": experiment_id, "baseline": 1}):
            status = "ready"
        else:
            status = "draft"
        if status != experiment["status"]:
            self.store.update("experiments", {"id": experiment_id}, {"status": status})

    # ---------------------------------------------------------------- workspaces

    def workspace(self, workspace_id: str) -> dict:
        return self._get("workspaces", workspace_id, "Workspace")

    def create_workspace(self, data: dict) -> dict:
        models.check(data, models.WORKSPACE)
        row = {**models.stamp("workspace"), "name": data["name"],
               "description": data.get("description", "")}
        self.store.insert("workspaces", row)
        return row

    def update_workspace(self, workspace_id: str, data: dict) -> dict:
        row = self._get("workspaces", workspace_id, "Workspace")
        models.check(data, {**models.WORKSPACE, "required": []})
        self.store.update("workspaces", {"id": row["id"]}, {**data, "updated_at": models.now()})
        return self.store.get("workspaces", workspace_id)

    def delete_workspace(self, workspace_id: str) -> None:
        self._get("workspaces", workspace_id, "Workspace")
        if self.store.count("experiments", {"workspace_id": workspace_id}):
            raise LabError("delete the workspace's experiments first", 409)
        self.store.delete("workspaces", {"id": workspace_id})

    # ---------------------------------------------------------------- experiments

    def create_experiment(self, data: dict) -> dict:
        models.check(data, models.experiment_schema(self.settings))
        if not data.get("workspace_id"):
            raise LabError("workspace_id is required")
        self._get("workspaces", data["workspace_id"], "Workspace")
        template = None
        if data.get("template"):
            template = templates.experiment(data["template"])
            if template is None:
                raise LabError("unknown experiment template")
        base = template or {}
        merged = {**{k: base[k] for k in ("title", "research_question", "decision_objective")
                     if k in base}, **data}
        for key in ("title", "research_question", "decision_objective"):
            if not merged.get(key):
                raise LabError(f"{key} is required")
        config = {"ticks": 48, "topic": "the proposal", "parameters": {},
                  **base.get("config", {}), **data.get("config", {})}
        config["ticks"] = min(config["ticks"], self.settings.max_ticks)
        config["parameters"] = models.parameters(config["parameters"], "config.parameters")
        row = {
            **models.stamp("experiment"), "workspace_id": data["workspace_id"],
            "title": merged["title"], "research_question": merged["research_question"],
            "decision_objective": merged["decision_objective"], "status": "draft", "version": 1,
            "base_seed": data.get("base_seed", 0),
            "replicates": data.get("replicates", min(5, self.settings.max_replicates)),
            "config": config, "budget": data.get("budget", {}),
            "objectives": data.get("objectives", base.get("objectives", [])),
            "template": data.get("template"),
        }
        with self.store.transaction():
            self.store.insert("experiments", row)
            if template:
                names = {}
                for spec in template["scenarios"]:
                    names[spec["name"]] = self._insert_scenario(
                        row["id"], spec["name"], spec["description"], spec["baseline"], {},
                        [models.intervention(s) for s in spec["interventions"]])["id"]
                for h in template["hypotheses"]:
                    self.store.insert("hypotheses", {
                        **models.stamp("hypothesis"), "experiment_id": row["id"],
                        "statement": h["statement"], "metric": h["metric"],
                        "direction": h["direction"], "scenario_id": names[h["scenario"]],
                        "min_effect": 0.0})
                spec = templates.population(template["population"])
                spec["size"] = min(spec["size"], self.settings.max_agents)
                self._insert_population(row, template["population"], spec, row["base_seed"])
        self.refresh_status(row["id"])
        return self.experiment(row["id"])

    def experiments(self, filters: dict, offset: int, limit: int) -> dict:
        page = self.page("experiments", filters, offset, limit)
        counts = self.store.child_counts("experiment_id", [e["id"] for e in page["items"]],
                                         ("runs", "scenarios", "reports"))
        for row in page["items"]:
            row["counts"] = counts[row["id"]]
        return page

    def experiment(self, experiment_id: str) -> dict:
        row = self._get("experiments", experiment_id, "Experiment")
        key = {"experiment_id": experiment_id}
        row["counts"] = {t: self.store.count(t, key) for t in
                         ("hypotheses", "scenarios", "runs", "tournaments", "reports")}
        return row

    def update_experiment(self, experiment_id: str, data: dict) -> dict:
        experiment = self._writable(experiment_id)
        schema = models.experiment_schema(self.settings)
        for fixed in ("workspace_id", "template"):
            schema["properties"].pop(fixed)
        models.check(data, schema)
        fields = dict(data)
        if "config" in fields:
            config = {**experiment["config"], **fields["config"]}
            config["parameters"] = models.parameters(config["parameters"], "config.parameters")
            fields["config"] = config
        if fields:
            self.store.update("experiments", {"id": experiment_id}, fields)
            self._touch(experiment)
        return self.experiment(experiment_id)

    def _require_idle(self, experiment_id: str) -> None:
        if self.store.count("runs", {"experiment_id": experiment_id, "status": list(ACTIVE)}):
            raise LabError("cancel or pause the experiment's active runs first", 409)

    def delete_experiment(self, experiment_id: str) -> None:
        self._get("experiments", experiment_id, "Experiment")
        self._require_idle(experiment_id)
        runs = self.store.find("runs", {"experiment_id": experiment_id}, columns=("id",))
        self.store.delete("experiments", {"id": experiment_id})
        for run in runs:
            self.runs.remove_files(run["id"])

    def archive_experiment(self, experiment_id: str) -> dict:
        self._writable(experiment_id)
        self._require_idle(experiment_id)
        self.store.update("experiments", {"id": experiment_id},
                          {"status": "archived", "updated_at": models.now()})
        return self.experiment(experiment_id)

    def resume_experiment(self, experiment_id: str) -> dict:
        """Unarchive and requeue paused runs."""
        self._get("experiments", experiment_id, "Experiment")
        self.store.update("experiments", {"id": experiment_id, "status": "archived"},
                          {"status": "draft", "updated_at": models.now()})
        for run in self.store.find("runs", {"experiment_id": experiment_id, "status": "paused"},
                                   columns=("id",)):
            self.runs.resume(run["id"])
        self.refresh_status(experiment_id)
        return self.experiment(experiment_id)

    def clone_experiment(self, experiment_id: str, data: dict) -> dict:
        """Copy the design (not the runs, tournaments or reports)."""
        models.check(data, models.obj({"title": models.text(200, 1)}))
        source = self._get("experiments", experiment_id, "Experiment")

        def fresh(row, kind, **changes):
            return {**row, **models.stamp(kind), **changes}

        with self.store.transaction():
            row = fresh(source, "experiment", title=data.get("title", f"{source['title']} (copy)"[:200]),
                        cloned_from=source["id"], status="draft", version=1, population_id=None)
            self.store.insert("experiments", row)
            key = {"experiment_id": experiment_id}
            if source["population_id"]:
                population = self.store.get("populations", source["population_id"])
                copied = fresh(population, "population", experiment_id=row["id"])
                self.store.insert("populations", copied)
                self.store.update("experiments", {"id": row["id"]}, {"population_id": copied["id"]})
            names: dict = {}
            for scenario in self.store.find("scenarios", key):
                copied = fresh(scenario, "scenario", experiment_id=row["id"],
                               parent_id=names.get(scenario["parent_id"]))
                names[scenario["id"]] = copied["id"]
                self.store.insert("scenarios", copied)
                for item in self._interventions(scenario["id"]):
                    self.store.insert("interventions", fresh(item, "intervention", scenario_id=copied["id"]))
            for hypothesis in self.store.find("hypotheses", key):
                self.store.insert("hypotheses", fresh(
                    hypothesis, "hypothesis", experiment_id=row["id"],
                    scenario_id=names.get(hypothesis["scenario_id"])))
        self.refresh_status(row["id"])
        return self.experiment(row["id"])

    # ---------------------------------------------------------------- hypotheses

    def _hypothesis_scenario(self, experiment_id: str, data: dict) -> None:
        scenario_id = data.get("scenario_id")
        if scenario_id and not self.store.count(
                "scenarios", {"id": scenario_id, "experiment_id": experiment_id}):
            raise LabError("scenario_id does not belong to this experiment")

    def create_hypothesis(self, experiment_id: str, data: dict) -> dict:
        experiment = self._writable(experiment_id)
        models.check(data, models.HYPOTHESIS)
        self._hypothesis_scenario(experiment_id, data)
        row = {**models.stamp("hypothesis"), "experiment_id": experiment_id,
               "scenario_id": None, "min_effect": 0.0, **data}
        self.store.insert("hypotheses", row)
        self._touch(experiment)
        return row

    def update_hypothesis(self, hypothesis_id: str, data: dict) -> dict:
        row = self._get("hypotheses", hypothesis_id, "Hypothesis")
        experiment = self._writable(row["experiment_id"])
        models.check(data, {**models.HYPOTHESIS, "required": []})
        self._hypothesis_scenario(row["experiment_id"], data)
        self.store.update("hypotheses", {"id": hypothesis_id}, {**data, "updated_at": models.now()})
        self._touch(experiment)
        return self.store.get("hypotheses", hypothesis_id)

    def delete_hypothesis(self, hypothesis_id: str) -> None:
        row = self._get("hypotheses", hypothesis_id, "Hypothesis")
        experiment = self._writable(row["experiment_id"])
        self.store.delete("hypotheses", {"id": hypothesis_id})
        self._touch(experiment)

    # ---------------------------------------------------------------- populations

    def _spec_from(self, data: dict) -> tuple[str, dict, int | None]:
        models.check(data, models.obj({
            "name": models.text(120, 1), "template": models.text(40), "spec": {"type": "object"},
            "size": models.integer(1, self.settings.max_agents), "seed": models.integer(0, 2**31)}))
        if ("template" in data) == ("spec" in data):
            raise LabError("give exactly one of template or spec")
        if "template" in data:
            spec = templates.population(data["template"])
            if spec is None:
                raise LabError("unknown population template")
        else:
            spec = dict(data["spec"])
        if "size" in data:
            spec["size"] = data["size"]
        return (data.get("name") or data.get("template") or "custom",
                models.population_spec(spec, self.settings), data.get("seed"))

    @staticmethod
    def _build(spec: dict, seed: int):
        try:
            return PopulationEngine().build(spec, seed)
        except (ValueError, KeyError, TypeError, ZeroDivisionError) as exc:
            raise LabError(f"population cannot be built: {exc}") from None

    def preview_population(self, data: dict) -> dict:
        name, spec, seed = self._spec_from(data)
        population = self._build(spec, seed or 0)
        return {"name": name, "spec": spec, "synthetic": True, "hash": population.hash,
                "stats": population_stats(population),
                "sample": [a.to_dict() for a in population.agents[:10]]}

    def _insert_population(self, experiment: dict, name: str, spec: dict, seed: int) -> dict:
        spec = models.population_spec(spec, self.settings)
        population = self._build(spec, seed)
        row = {**models.stamp("population"), "experiment_id": experiment["id"], "name": name,
               "spec": spec, "seed": seed, "size": len(population.agents), "hash": population.hash,
               "stats": population_stats(population), "snapshot": population.snapshot(), "synthetic": 1}
        self.store.insert("populations", row)
        self.store.update("experiments", {"id": experiment["id"]}, {"population_id": row["id"]})
        return row

    def create_population(self, experiment_id: str, data: dict) -> dict:
        experiment = self._writable(experiment_id)
        self._require_idle(experiment_id)
        name, spec, seed = self._spec_from(data)
        with self.store.transaction():
            row = self._insert_population(experiment, name, spec,
                                          experiment["base_seed"] if seed is None else seed)
        self._touch(experiment)
        return self.population(row["id"])

    def population(self, population_id: str) -> dict:
        row = self._get("populations", population_id, "Population")
        snapshot = row.pop("snapshot")
        # Populations stored before the histogram was part of the statistics
        if "opinion_histogram" not in row["stats"]:
            row["stats"]["opinion_histogram"] = opinion_histogram(
                [a["opinion"] for a in snapshot["agents"]])
        row["synthetic"] = True
        return row

    def agents(self, population_id: str, offset: int, limit: int) -> dict:
        row = self._get("populations", population_id, "Population")
        agents = row["snapshot"]["agents"]
        return {"items": agents[offset:offset + limit], "total": len(agents), "offset": offset,
                "limit": limit, "synthetic": True}

    # ---------------------------------------------------------------- scenarios

    def _interventions(self, scenario_id: str) -> list[dict]:
        return self.store.find("interventions", {"scenario_id": scenario_id}, order="position, id")

    def scenario(self, scenario_id: str) -> dict:
        row = self._get("scenarios", scenario_id, "Scenario")
        row["baseline"] = bool(row["baseline"])
        row["interventions"] = self._interventions(scenario_id)
        return row

    def scenarios(self, experiment_id: str) -> list[dict]:
        self._get("experiments", experiment_id, "Experiment")
        return [self.scenario(s["id"]) for s in self.store.find(
            "scenarios", {"experiment_id": experiment_id}, order="baseline DESC, created_at, id")]

    def _insert_scenario(self, experiment_id, name, description, baseline, parameters, steps,
                         parent_id=None, sweep=None) -> dict:
        if self.store.count("scenarios", {"experiment_id": experiment_id}) >= self.settings.max_scenarios:
            raise LabError(f"at most {self.settings.max_scenarios} scenarios per experiment", 409)
        if self.store.count("scenarios", {"experiment_id": experiment_id, "name": name}):
            raise LabError("a scenario with this name already exists", 409)
        if baseline and self.store.count("scenarios", {"experiment_id": experiment_id, "baseline": 1}):
            raise LabError("the experiment already has a baseline", 409)
        row = {**models.stamp("scenario"), "experiment_id": experiment_id, "name": name,
               "description": description, "baseline": int(baseline), "parameters": parameters,
               "parent_id": parent_id, "sweep": sweep}
        self.store.insert("scenarios", row)
        for position, spec in enumerate(steps):
            self.store.insert("interventions", {
                **models.stamp("intervention"), "scenario_id": row["id"], "position": position,
                "spec": spec})
        return row

    def create_scenario(self, experiment_id: str, data: dict) -> dict:
        experiment = self._writable(experiment_id)
        models.check(data, models.SCENARIO)
        steps = [models.intervention(s) for s in data.get("interventions", [])]
        with self.store.transaction():
            row = self._insert_scenario(
                experiment_id, data["name"], data.get("description", ""), data.get("baseline", False),
                models.parameters(data.get("parameters", {})), steps)
        self._touch(experiment)
        return self.scenario(row["id"])

    def update_scenario(self, scenario_id: str, data: dict) -> dict:
        row = self._get("scenarios", scenario_id, "Scenario")
        experiment = self._writable(row["experiment_id"])
        schema = {**models.SCENARIO, "required": [], "properties": {
            k: v for k, v in models.SCENARIO["properties"].items() if k != "interventions"}}
        models.check(data, schema)
        fields = dict(data)
        if "parameters" in fields:
            fields["parameters"] = models.parameters(fields["parameters"])
        if "baseline" in fields:
            fields["baseline"] = int(fields["baseline"])
        try:
            self.store.update("scenarios", {"id": scenario_id}, {**fields, "updated_at": models.now()})
        except sqlite3.IntegrityError:
            raise LabError("scenario name or baseline conflicts with another scenario", 409) from None
        self._touch(experiment)
        return self.scenario(scenario_id)

    def delete_scenario(self, scenario_id: str) -> None:
        row = self._get("scenarios", scenario_id, "Scenario")
        experiment = self._writable(row["experiment_id"])
        if self.store.count("runs", {"scenario_id": scenario_id}):
            raise LabError("the scenario has runs that reports may cite; it cannot be deleted", 409)
        self.store.delete("scenarios", {"id": scenario_id})
        self._touch(experiment)

    def branch_scenario(self, scenario_id: str, data: dict) -> dict:
        source = self.scenario(scenario_id)
        experiment = self._writable(source["experiment_id"])
        models.check(data, models.obj({
            "name": models.text(120, 1), "description": models.text(2000),
            "parameters": {"type": "object"},
            "add_interventions": models.array({"type": "object"}, 100),
            "remove_intervention_ids": models.array(models.text(32), 100)}, ("name",)))
        removed = set(data.get("remove_intervention_ids", []))
        if removed - {i["id"] for i in source["interventions"]}:
            raise LabError("remove_intervention_ids must belong to the source scenario")
        steps = [i["spec"] for i in source["interventions"] if i["id"] not in removed]
        steps += [models.intervention(s) for s in data.get("add_interventions", [])]
        parameters = {**source["parameters"], **models.parameters(data.get("parameters", {}))}
        with self.store.transaction():
            row = self._insert_scenario(source["experiment_id"], data["name"],
                                        data.get("description", source["description"]), False,
                                        parameters, steps, parent_id=source["id"])
        self._touch(experiment)
        return self.scenario(row["id"])

    def add_intervention(self, scenario_id: str, data: dict) -> dict:
        scenario = self.scenario(scenario_id)
        experiment = self._writable(scenario["experiment_id"])
        spec = models.intervention(data)
        if len(scenario["interventions"]) >= 100:
            raise LabError("at most 100 interventions per scenario", 409)
        position = max((i["position"] for i in scenario["interventions"]), default=-1) + 1
        row = {**models.stamp("intervention"), "scenario_id": scenario_id, "position": position,
               "spec": spec}
        self.store.insert("interventions", row)
        self._touch(experiment)
        return row

    def delete_intervention(self, intervention_id: str) -> None:
        row = self._get("interventions", intervention_id, "Intervention")
        scenario = self.store.get("scenarios", row["scenario_id"])
        experiment = self._writable(scenario["experiment_id"])
        self.store.delete("interventions", {"id": intervention_id})
        self._touch(experiment)

    # ---------------------------------------------------------------- what-if

    def sweep(self, experiment_id: str, data: dict) -> dict:
        """Generate scenarios from parameter values: a full grid, or one parameter at a time."""
        experiment = self._writable(experiment_id)
        models.check(data, models.obj({
            "parameters": {"type": "object"}, "base_scenario_id": models.text(32),
            "mode": {"type": "string", "enum": ["grid", "one_at_a_time"]}}, ("parameters",)))
        grid = data["parameters"]
        if not 1 <= len(grid) <= 6 or not all(isinstance(v, list) and 1 <= len(v) <= 20 for v in grid.values()):
            raise LabError("parameters must map 1..6 keys to lists of 1..20 values")
        values = {}
        for key, options in grid.items():
            values[key] = [models.parameters({key: v})[key] for v in options]
            if len(set(values[key])) != len(values[key]):
                raise LabError(f"duplicate values for {key}")
        if data.get("base_scenario_id"):
            base = self.scenario(data["base_scenario_id"])
            if base["experiment_id"] != experiment_id:
                raise LabError("base_scenario_id does not belong to this experiment")
        else:
            base = next((s for s in self.scenarios(experiment_id) if s["baseline"]), None)
            if base is None:
                raise LabError("the experiment has no baseline scenario", 409)
        steps = [i["spec"] for i in base["interventions"]]
        mode = data.get("mode", "grid")
        product = 1
        for options in values.values():
            product *= len(options)
        if (product if mode == "grid" else sum(map(len, values.values()))) > self.settings.max_scenarios:
            raise LabError(f"the sweep exceeds {self.settings.max_scenarios} scenarios")
        template = Scenario("sweep", dict(base["parameters"]), steps)
        if mode == "grid":
            generated = list(zip(parameter_sweep(values, template),
                                 (dict(zip(values, c)) for c in itertools.product(*values.values()))))
        else:
            generated = [(s, {key: v}) for key, options in values.items()
                         for v, s in zip(options, parameter_sweep({key: options}, template))]
        sweep_id = uuid.uuid4().hex[:12]
        created = []
        with self.store.transaction():
            for scenario, point in generated:
                label = ",".join(f"{k}={v}" for k, v in point.items())
                row = self._insert_scenario(
                    experiment_id, f"{base['name'][:40]} [{label[:60]}] {sweep_id[:4]}-{len(created)}",
                    "parameter sweep", False, scenario.parameters, steps, parent_id=base["id"],
                    sweep={"sweep_id": sweep_id, "mode": mode, "point": point})
                created.append(row["id"])
        self._touch(experiment)
        return {"sweep_id": sweep_id, "base_scenario_id": base["id"],
                "scenarios": [self.scenario(i) for i in created]}

    def sensitivity(self, experiment_id: str, metric: str | None, reference_id: str | None) -> dict:
        experiment = self._get("experiments", experiment_id, "Experiment")
        if metric and metric not in COMPARABLE_METRICS:
            raise LabError("unknown metric")
        data = self.run_data(experiment)
        by_id = {s["id"]: s for s in data}
        reference_id = reference_id or next((s["id"] for s in data if s["baseline"]), None)
        if reference_id not in by_id:
            raise LabError("no completed runs for the reference scenario", 409)
        for entry in data:
            scenario = self.scenario(entry["id"])
            config = models.run_config(experiment, scenario["parameters"])
            entry["effective"] = {k: models.parameter_value(config, k) for k in models.PARAMETER_BOUNDS}
            entry["intervention_key"] = digest([i["spec"] for i in scenario["interventions"]])
        metrics = [metric] if metric else ["mean_opinion", "variance", "consensus"]
        return {"reference_id": reference_id, "method": "one-at-a-time; least-squares slope of the "
                "replicate means against the parameter value",
                "parameters": analytics.sensitivity(data, reference_id, metrics)}

    # ---------------------------------------------------------------- runs

    def _scenario_hash(self, scenario: dict) -> str:
        return digest({"parameters": scenario["parameters"],
                       "interventions": [i["spec"] for i in scenario["interventions"]]})

    def _conditions_hash(self, experiment: dict, population_hash: str) -> str:
        return digest({"population": population_hash, "config": experiment["config"],
                       "engine": ENGINE_VERSION})

    def _check_targets(self, scenario: dict, population, ticks: int) -> None:
        groups = {a.group for a in population.agents}
        agents = {a.id for a in population.agents}
        for item in scenario["interventions"]:
            spec = item["spec"]
            label = f"scenario '{scenario['name']}', intervention {item['id']}"
            target = spec.get("target", {})
            named = set(target.get("ids", []))
            named |= {a for edge in spec.get("edges", []) for a in edge}
            if "followee" in spec:
                named.add(spec["followee"])
            if spec["tick"] >= ticks:
                raise LabError(f"{label}: tick is beyond the {ticks} simulated ticks")
            if "group" in target and target["group"] not in groups:
                raise LabError(f"{label}: unknown group")
            if named - agents:
                raise LabError(f"{label}: unknown agent id")

    def create_runs(self, experiment_id: str, data: dict) -> list[dict]:
        if self.runs.draining or is_shutting_down():
            raise LabError("the server is shutting down", 503)
        experiment = self._writable(experiment_id)
        models.check(data, models.obj({
            "scenario_ids": models.array(models.text(32), self.settings.max_scenarios, 1),
            "replicates": models.integer(1, self.settings.max_replicates),
            "agent_policy": {"type": "string", "enum": ["rule", "llm"]}}))
        if not experiment["population_id"]:
            raise LabError("configure a population first", 409)
        scenarios = self.scenarios(experiment_id)
        if not any(s["baseline"] for s in scenarios):
            raise LabError("the experiment needs a baseline scenario", 409)
        if "scenario_ids" in data:
            wanted = set(data["scenario_ids"])
            if wanted - {s["id"] for s in scenarios}:
                raise LabError("scenario_ids must belong to this experiment")
            scenarios = [s for s in scenarios if s["id"] in wanted]
        replicates = data.get("replicates", experiment["replicates"])
        # Cheap early refusal before building anything; the binding check is below.
        if (self.store.count("runs", {"status": list(ACTIVE)}) + len(scenarios) * replicates
                > self.settings.max_queued_runs):
            raise LabError("too many runs are queued; try again later", 429)
        population_row = self.store.get("populations", experiment["population_id"])
        population = load_population(population_row)
        if (data.get("agent_policy") == "llm" or any(a.policy == "llm" for a in population.agents)):
            self._require_llm_provider()
        ticks = experiment["config"]["ticks"]
        conditions = self._conditions_hash(experiment, population_row["hash"])
        rows = []
        for scenario in scenarios:
            self._check_targets(scenario, population, ticks)
            plan = {"config": models.run_config(experiment, scenario["parameters"]),
                    "interventions": [i["spec"] for i in scenario["interventions"]],
                    "budget": experiment["budget"], "experiment_version": experiment["version"]}
            for replicate in range(replicates):
                rows.append({
                    **models.stamp("run"), "experiment_id": experiment_id,
                    "scenario_id": scenario["id"], "population_id": population_row["id"],
                    "replicate": replicate, "seed": experiment["base_seed"] + replicate,
                    "status": "queued", "tick": 0, "ticks_total": ticks,
                    "agent_policy": data.get("agent_policy", "rule"), "conditions_hash": conditions,
                    "scenario_hash": self._scenario_hash(scenario),
                    "engine_version": ENGINE_VERSION, "plan": plan})
        with self.store.transaction():
            # Inside the write transaction: concurrent requests cannot both pass.
            queued = self.store.count("runs", {"status": list(ACTIVE)})
            if queued + len(rows) > self.settings.max_queued_runs:
                raise LabError("too many runs are queued; try again later", 429)
            for row in rows:
                self.store.insert("runs", row)
        self.refresh_status(experiment_id)
        logger.info("queued %d run(s)", len(rows), extra={"experiment_id": experiment_id})
        for row in rows:
            self.runs.submit(row["id"])
        return [self.run(row["id"]) for row in rows]

    def _require_llm_provider(self) -> None:
        """Refuse language-model runs that would only record offline placeholders."""
        try:
            name = self.runs.provider_factory().name
        except ProviderError:
            return  # a misconfigured provider is reported by the run itself
        if name == "offline":
            raise LabError(OFFLINE_LLM_MESSAGE, 409)

    def run(self, run_id: str, detail: bool = False) -> dict:
        row = self._get("runs", run_id, "Run")
        row.pop("plan")
        if not detail:
            row.pop("summary")
            row.pop("manifest")
            row.pop("usage")
        row["progress"] = {"tick": row["tick"], "total": row["ticks_total"],
                           "fraction": row["tick"] / row["ticks_total"]}
        row["requested"] = self.runs.requested(run_id)
        return row

    def list_runs(self, experiment_id: str, offset: int, limit: int) -> dict:
        self._get("experiments", experiment_id, "Experiment")
        page = self.page("runs", {"experiment_id": experiment_id}, offset, limit, columns=("id",))
        page["items"] = [self.run(r["id"]) for r in page["items"]]
        return page

    def control_run(self, run_id: str, action: str) -> dict:
        getattr(self.runs, action)(run_id)
        return self.run(run_id)

    def run_metrics(self, run_id: str, offset: int, limit: int) -> dict:
        run = self._get("runs", run_id, "Run")
        rows = self.store.find("run_ticks", {"run_id": run_id}, order="tick", offset=offset, limit=limit)
        return {"ticks": [r["data"] for r in rows],
                "total_ticks": self.store.count("run_ticks", {"run_id": run_id}),
                "final": self.store.find("metrics", {"run_id": run_id}, order="name"),
                "summary": run["summary"], "offset": offset, "limit": limit}

    def events(self, run_id: str, cursor: int, limit: int) -> dict:
        run = self._get("runs", run_id, "Run")
        return {**self.runs.read_events(run_id, cursor, limit), "status": run["status"]}

    # ---------------------------------------------------------------- analysis

    def _current_runs(self, experiment: dict, columns: tuple | None = None):
        """Comparable completed runs as ``(scenario, {seed: run})``: same population,
        configuration, engine, agent policy and current scenario definition; latest run per seed."""
        if not experiment["population_id"]:
            return
        found = self.store.find("populations", {"id": experiment["population_id"]},
                                columns=("hash",))
        if not found:
            raise LabError("Population not found", 404)
        conditions = self._conditions_hash(experiment, found[0]["hash"])
        completed = self.store.find("runs", {
            "experiment_id": experiment["id"], "status": "completed",
            "conditions_hash": conditions}, order="finished_at, id", columns=columns)
        if not completed:
            return
        policy = completed[-1]["agent_policy"]
        seeds = range(experiment["base_seed"], experiment["base_seed"] + self.settings.max_replicates)
        for scenario in self.scenarios(experiment["id"]):
            current = self._scenario_hash(scenario)
            latest = {r["seed"]: r for r in completed
                      if r["scenario_id"] == scenario["id"] and r["scenario_hash"] == current
                      and r["agent_policy"] == policy and r["seed"] in seeds}
            if latest:
                yield scenario, latest

    def _current_run_ids(self, experiment_id: str) -> set[str]:
        experiment = self._get("experiments", experiment_id, "Experiment")
        columns = ("id", "seed", "scenario_id", "scenario_hash", "agent_policy")
        return {run["id"] for _, latest in self._current_runs(experiment, columns)
                for run in latest.values()}

    def run_data(self, experiment: dict) -> list[dict]:
        out = []
        for scenario, latest in self._current_runs(experiment):
            runs = {}
            for seed, run in latest.items():
                metric_ids = {m["name"]: m["id"] for m in
                              self.store.find("metrics", {"run_id": run["id"]}, order="name")}
                runs[seed] = {
                    "run_id": run["id"], "outcomes": final_outcomes(run["summary"]),
                    "metric_ids": metric_ids, "clusters": run["summary"]["behaviour_clusters"],
                    "usage": run["usage"], "manifest": run["manifest"],
                    "series": [t["data"] for t in
                               self.store.find("run_ticks", {"run_id": run["id"]}, order="tick")]}
            out.append({"id": scenario["id"], "name": scenario["name"],
                        "baseline": scenario["baseline"], "runs": runs})
        return out

    def compare(self, experiment_id: str) -> dict:
        data = self.run_data(self._get("experiments", experiment_id, "Experiment"))
        if not data:
            raise LabError("no completed runs for the current design", 409)
        return analytics.compare(data)

    def create_tournament(self, experiment_id: str, data: dict) -> dict:
        experiment = self._writable(experiment_id)
        models.check(data, models.obj({
            "objectives": models.objectives_schema(),
            "scenario_ids": models.array(models.text(32), self.settings.max_scenarios, 2),
            "bootstrap": models.integer(100, 5000), "seed": models.integer(0, 2**31)}))
        objectives = data.get("objectives") or experiment["objectives"]
        entries = self.run_data(experiment)
        if "scenario_ids" in data:
            missing = set(data["scenario_ids"]) - {s["id"] for s in entries}
            if missing:
                raise LabError("some scenarios have no completed runs for the current design", 409)
            entries = [s for s in entries if s["id"] in set(data["scenario_ids"])]
        result = tournament.evaluate(
            {s["id"]: s for s in entries}, objectives,
            iterations=data.get("bootstrap", DEFAULT_BOOTSTRAP),
            seed=data.get("seed", experiment["base_seed"]))
        row = {**models.stamp("tournament"), "experiment_id": experiment_id,
               "objectives": objectives, "result": result}
        self.store.insert("tournaments", row)
        return {**row, "outdated": False}

    @staticmethod
    def _outdated(tournament: dict, current: set[str]) -> bool:
        """True when a run the tournament ranked is no longer part of the current results."""
        return any(not set(s["run_ids"]) <= current for s in tournament["result"]["strategies"])

    def tournament(self, tournament_id: str) -> dict:
        row = self._get("tournaments", tournament_id, "Tournament")
        row["outdated"] = self._outdated(row, self._current_run_ids(row["experiment_id"]))
        return row

    def tournaments(self, experiment_id: str, offset: int, limit: int) -> dict:
        current = self._current_run_ids(experiment_id)
        page = self.page("tournaments", {"experiment_id": experiment_id}, offset, limit)
        page["items"] = [{**{k: t[k] for k in ("id", "experiment_id", "objectives", "created_at")},
                          "outdated": self._outdated(t, current)} for t in page["items"]]
        return page

    def create_report(self, experiment_id: str, data: dict) -> dict:
        experiment = self._writable(experiment_id)
        models.check(data, models.obj({"tournament_id": models.text(32),
                                       "narrative": {"type": "boolean"}}))
        entries = self.run_data(experiment)
        if not entries:
            raise LabError("no completed runs for the current design", 409)
        # A tournament is only cited if all of its runs belong to the current results.
        current = {r["run_id"] for s in entries for r in s["runs"].values()}

        if data.get("tournament_id"):
            chosen = self._get("tournaments", data["tournament_id"], "Tournament")
            if chosen["experiment_id"] != experiment_id:
                raise LabError("tournament_id does not belong to this experiment")
            if self._outdated(chosen, current):
                raise LabError("the tournament is based on outdated runs; run a new one", 409)
        else:
            found = [t for t in self.store.find("tournaments", {"experiment_id": experiment_id})
                     if not self._outdated(t, current)]
            chosen = found[-1] if found else None
        population = self.store.get("populations", experiment["population_id"])
        content = reporting.build(
            experiment, population, self.store.find("hypotheses", {"experiment_id": experiment_id}),
            self.scenarios(experiment_id), entries, chosen)
        if data.get("narrative"):
            content["llm_interpretation"] = reporting.narrative(content, self.provider_factory)
        row = {**models.stamp("report"), "experiment_id": experiment_id,
               "tournament_id": chosen["id"] if chosen else None, "content": content,
               "markdown": reporting.markdown(content)}
        self.store.insert("reports", row)
        return row

    def report(self, report_id: str) -> dict:
        return self._get("reports", report_id, "Report")

    def evidence(self, evidence_id: str) -> dict:
        """Resolve an id cited by a tournament or report."""
        kinds = {"run_": "runs", "met_": "metrics", "obs_": "observations"}
        table = next((t for p, t in kinds.items() if evidence_id.startswith(p)), None)
        if table is None:
            raise LabError("not an evidence id")
        if table == "runs":
            return {"type": "run", "record": self.run(evidence_id, detail=True)}
        return {"type": table.rstrip("s"), "record": self._get(table, evidence_id, "Evidence")}
