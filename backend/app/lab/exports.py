"""CSV, JSON and zip exports."""

from __future__ import annotations

import csv
import io
import json
import zipfile

from .report import DISCLAIMER, LIMITATIONS, _md

_FORMULA = ("=", "+", "-", "@", "\t", "\r", "\n")


def csv_cell(value):
    """Neutralise spreadsheet formulas in text; numbers stay numbers."""
    if isinstance(value, (dict, list)):
        value = json.dumps(value, ensure_ascii=False, sort_keys=True)
    if isinstance(value, str):
        stripped = value.lstrip()
        leading = value[:len(value) - len(stripped)]
        if stripped.startswith(_FORMULA) or any(c in "\t\r\n" for c in leading):
            return "'" + value
    return value


def to_csv(rows: list[dict], columns: list[str] | None = None) -> str:
    columns = columns or list(dict.fromkeys(key for row in rows for key in row))
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow([csv_cell(c) for c in columns])
    for row in rows:
        writer.writerow([csv_cell(row.get(c)) for c in columns])
    return buffer.getvalue()


def compare_rows(comparison: dict) -> list[dict]:
    rows = []
    for scenario in comparison["scenarios"]:
        for name, stats in scenario["metrics"].items():
            effect = scenario.get("effects_vs_baseline", {}).get(name, {})
            ci = stats["ci95"] or [None, None]
            rows.append({
                "scenario_id": scenario["scenario_id"], "scenario": scenario["name"], "metric": name,
                "kind": stats["kind"], "n": stats["n"], "mean": stats["mean"], "sd": stats["sd"],
                "ci95_low": ci[0], "ci95_high": ci[1], "ci_kind": stats["ci_kind"],
                "no_variation": stats["no_variation"], "difference_vs_baseline": effect.get("difference"),
                "hedges_g": effect.get("hedges_g")})
    return rows


def tournament_rows(tournament: dict) -> list[dict]:
    return [{k: s[k] for k in ("rank", "scenario_id", "name", "weighted_sum", "topsis", "topsis_rank",
                               "p_first", "feasible", "violated")}
            for s in tournament["result"]["strategies"]]


def bundle(service, experiment_id: str) -> bytes:
    """The whole experiment as a zip. Only server-generated ids become file names."""
    store = service.store
    experiment = service.experiment(experiment_id)
    key = {"experiment_id": experiment_id}
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        def add_json(name, value):
            archive.writestr(name, json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True))

        add_json("experiment.json", {**experiment, "disclaimer": DISCLAIMER})
        add_json("hypotheses.json", store.find("hypotheses", key))
        add_json("scenarios.json", service.scenarios(experiment_id))
        for population in store.find("populations", key):
            add_json(f"populations/{population['id']}.json",
                     {"synthetic": True, "id": population["id"], "hash": population["hash"],
                      "seed": population["seed"], "spec": population["spec"],
                      "snapshot": population["snapshot"]})
        final_rows = []
        for run in store.find("runs", key):
            base = f"runs/{run['id']}"
            add_json(f"{base}/manifest.json",
                     run["manifest"] or {"run_id": run["id"], "status": run["status"]})
            ticks = [t["data"] for t in store.find("run_ticks", {"run_id": run["id"]}, order="tick")]
            archive.writestr(f"{base}/ticks.csv", to_csv(ticks))
            for metric in store.find("metrics", {"run_id": run["id"]}, order="name"):
                final_rows.append({"metric_id": metric["id"], "run_id": run["id"],
                                   "scenario_id": run["scenario_id"], "seed": run["seed"],
                                   "name": metric["name"], "value": metric["value"],
                                   "kind": metric["kind"]})
        archive.writestr("metrics.csv", to_csv(final_rows, [
            "metric_id", "run_id", "scenario_id", "seed", "name", "value", "kind"]))
        add_json("observations.json", [o for run in store.find("runs", key, columns=("id",))
                                       for o in store.find("observations", {"run_id": run["id"]})])
        for tournament in store.find("tournaments", key):
            add_json(f"tournaments/{tournament['id']}.json", tournament)
        reports = store.find("reports", key)
        for report in reports:
            add_json(f"reports/{report['id']}.json", report["content"])
            archive.writestr(f"reports/{report['id']}.md", report["markdown"])
        if reports:
            archive.writestr("report.md", reports[-1]["markdown"])
        limitations = reports[-1]["content"]["limitations"] if reports else LIMITATIONS
        archive.writestr("limitations.md", "\n".join(
            ["# Limitations", "", DISCLAIMER, ""] + [f"- {_md(item)}" for item in limitations]) + "\n")
    return buffer.getvalue()
