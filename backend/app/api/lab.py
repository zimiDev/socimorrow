"""REST API of the Decision Lab, mounted at ``/api/lab``. See docs/lab/api.md."""

import functools
import json
import re

from flask import Blueprint, Response, current_app, jsonify, request

from .. import lab
from ..engine import ENGINE_VERSION
from ..lab import exports, models, templates
from ..lab.models import LabError, LabSettings
from ..providers import PROVIDERS, ProviderError, describe, test_connection
from ..utils.errors import internal_error_response, mark_public_error, sanitize_text
from ..utils.ids import is_valid_id

lab_bp = Blueprint("lab", __name__)

MAX_BODY = 256 * 1024
MAX_PAGE = 200

_ID_ARGS = {"workspace_id": "lab_workspace", "reference_id": "lab_scenario"}


def settings_from(config) -> LabSettings:
    return LabSettings(
        db_path=config["LAB_DB_PATH"], max_agents=config["LAB_MAX_AGENTS"],
        max_ticks=config["LAB_MAX_TICKS"], max_replicates=config["LAB_MAX_REPLICATES"],
        max_scenarios=config["LAB_MAX_SCENARIOS"],
        max_concurrent_runs=config["LAB_MAX_CONCURRENT_RUNS"],
        max_queued_runs=config["LAB_MAX_QUEUED_RUNS"],
        checkpoint_every=config["LAB_CHECKPOINT_EVERY"],
        max_llm_calls=config["LAB_MAX_LLM_CALLS"], max_tokens=config["LAB_MAX_TOKENS"],
        max_cost=config["LAB_MAX_COST"])


def service():
    return lab.get_service(settings_from(current_app.config))


def _fail(message: str, status: int = 400):
    if status >= 500:
        mark_public_error()
    return jsonify(success=False, error=message), status


@lab_bp.before_request
def validate_lab_request():
    for key, value in (request.view_args or {}).items():
        if key == "evidence_id":
            if not any(is_valid_id(k, value) for k in ("lab_run", "lab_metric", "lab_observation")):
                return _fail("Invalid evidence id")
        elif key.endswith("_id") and not is_valid_id("lab_" + key[:-3], value):
            return _fail(f"Invalid {key[:-3]} id")
    for key, kind in _ID_ARGS.items():
        if (value := request.args.get(key)) and not is_valid_id(kind, value):
            return _fail(f"Invalid {key}")
    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        if (request.content_length or 0) > MAX_BODY or len(request.get_data(cache=True)) > MAX_BODY:
            return _fail("Request body is too large", 413)
    return None


def route(rule: str, method: str = "GET", status: int = 200, limited: bool = False):
    """Register a view returning the ``data`` of the success envelope (or a Response)."""
    def register(view):
        @functools.wraps(view)
        def wrapped(**kwargs):
            try:
                if limited:
                    bucket = current_app.extensions["rate_limits"]["expensive"]
                    if bucket and (wait := bucket.consume(request.remote_addr or "unknown")):
                        return jsonify(success=False, error="Too many requests; try again later"), \
                            429, {"Retry-After": str(wait)}
                result = view(**kwargs)
                if isinstance(result, Response):
                    return result
                return jsonify(success=True, data=result), status
            except LabError as error:
                if error.status == 503 and error.public_message == "the server is shutting down":
                    # Preserve the existing documented readiness response, not exception text.
                    return _fail("the server is shutting down", 503)
                if error.status >= 500:
                    current_app.logger.warning("Lab service returned status %s", error.status)
                    return _fail("The lab service is unavailable; try again later.", error.status)
                return _fail(sanitize_text(error.public_message), error.status)
            except Exception:
                return internal_error_response()

        lab_bp.add_url_rule(rule, f"{method}_{view.__name__}", wrapped, methods=[method])
        return view

    return register


def body() -> dict:
    raw = request.get_data(cache=True)
    if not raw:
        return {}
    try:
        data = request.get_json(silent=True) if request.is_json else None
    except RecursionError:  # silent=True only swallows ValueError
        raise LabError("Request body is nested too deeply") from None
    if not isinstance(data, dict):
        raise LabError("Request body must be a JSON object")
    return data


def query_int(name: str, default: int, low: int, high: int) -> int:
    raw = request.args.get(name)
    if raw is None:
        return default
    if not re.fullmatch(r"\d{1,15}", raw) or not low <= int(raw) <= high:
        raise LabError(f"{name} must be an integer from {low} to {high}")
    return int(raw)


def paging(default: int = 50, maximum: int = MAX_PAGE) -> tuple[int, int]:
    return query_int("offset", 0, 0, 10**12), query_int("limit", default, 1, maximum)


def listing(table: str, filters: dict, **kwargs) -> dict:
    offset, limit = paging()
    return service().page(table, filters, offset, limit, **kwargs)


def fmt(*allowed: str) -> str:
    value = request.args.get("format", allowed[0])
    if value not in allowed:
        raise LabError(f"format must be one of {', '.join(allowed)}")
    return value


def download(content, mimetype: str, filename: str) -> Response:
    return Response(content, mimetype=mimetype,
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


def csv_response(rows: list, name: str) -> Response:
    return download(exports.to_csv(rows), "text/csv", f"{name}.csv")


# ---------------------------------------------------------------- meta, templates, providers

@route("/meta")
def meta():
    s = settings_from(current_app.config)
    return {"engine_version": ENGINE_VERSION, "schema_version": models.SCHEMA_VERSION,
            "source_url": current_app.config["SOURCE_URL"],
            "limits": {k: getattr(s, k) for k in (
                "max_agents", "max_ticks", "max_replicates", "max_scenarios",
                "max_concurrent_runs", "max_queued_runs")},
            "metrics": models.OUTCOME_METRICS,
            "parameters": {k: v and list(v) for k, v in models.PARAMETER_BOUNDS.items()},
            "parameter_types": {k: models.parameter_type(k) for k in models.PARAMETER_BOUNDS}}


@route("/templates")
def list_templates():
    return [{"key": k, "title": v["title"], "research_question": v["research_question"]}
            for k, v in templates.EXPERIMENTS.items()]


@route("/templates/<key>")
def get_template(key):
    found = templates.experiment(key)
    if found is None:
        raise LabError("Template not found", 404)
    return {"key": key, **found}


@route("/population-templates")
def population_templates():
    return [{"key": k, "spec": templates.population(k), "synthetic": True}
            for k in templates.POPULATIONS]


def _provider_info(name: str) -> dict:
    try:
        info = describe(service().provider_factory({"provider": name}))
        return {**info, "configured": info["has_key"] or name in ("offline", "ollama")}
    except ProviderError as error:
        return {"provider": name, "configured": False, "message": str(error)}


@route("/providers")
def providers():
    try:
        active = service().provider_factory().name
    except ProviderError:
        active = None
    return {"active": active, "providers": [_provider_info(name) for name in PROVIDERS],
            "configuration": "server environment only; keys cannot be submitted over the API"}


@route("/providers/test", "POST", limited=True)
def provider_test():
    data = body()
    models.check(data, models.obj({"provider": {"type": "string", "enum": list(PROVIDERS)}}))
    return test_connection(data or None)


# ---------------------------------------------------------------- workspaces

@route("/workspaces")
def list_workspaces():
    return listing("workspaces", {})


@route("/workspaces", "POST", 201)
def create_workspace():
    return service().create_workspace(body())


@route("/workspaces/<workspace_id>")
def get_workspace(workspace_id):
    return service().workspace(workspace_id)


@route("/workspaces/<workspace_id>", "PATCH")
def patch_workspace(workspace_id):
    return service().update_workspace(workspace_id, body())


@route("/workspaces/<workspace_id>", "DELETE")
def delete_workspace(workspace_id):
    service().delete_workspace(workspace_id)
    return {"deleted": workspace_id}


# ---------------------------------------------------------------- experiments

@route("/experiments")
def list_experiments():
    filters = {k: v for k in ("workspace_id", "status") if (v := request.args.get(k))}
    return service().experiments(filters, *paging())


@route("/experiments", "POST", 201)
def create_experiment():
    return service().create_experiment(body())


@route("/experiments/<experiment_id>")
def get_experiment(experiment_id):
    return service().experiment(experiment_id)


@route("/experiments/<experiment_id>", "PATCH")
def patch_experiment(experiment_id):
    return service().update_experiment(experiment_id, body())


@route("/experiments/<experiment_id>", "DELETE")
def delete_experiment(experiment_id):
    service().delete_experiment(experiment_id)
    return {"deleted": experiment_id}


@route("/experiments/<experiment_id>/clone", "POST", 201)
def clone_experiment(experiment_id):
    return service().clone_experiment(experiment_id, body())


@route("/experiments/<experiment_id>/archive", "POST")
def archive_experiment(experiment_id):
    return service().archive_experiment(experiment_id)


@route("/experiments/<experiment_id>/resume", "POST", limited=True)
def resume_experiment(experiment_id):
    return service().resume_experiment(experiment_id)


# ---------------------------------------------------------------- hypotheses

@route("/experiments/<experiment_id>/hypotheses")
def list_hypotheses(experiment_id):
    service().experiment(experiment_id)
    return listing("hypotheses", {"experiment_id": experiment_id})


@route("/experiments/<experiment_id>/hypotheses", "POST", 201)
def create_hypothesis(experiment_id):
    return service().create_hypothesis(experiment_id, body())


@route("/hypotheses/<hypothesis_id>", "PATCH")
def patch_hypothesis(hypothesis_id):
    return service().update_hypothesis(hypothesis_id, body())


@route("/hypotheses/<hypothesis_id>", "DELETE")
def delete_hypothesis(hypothesis_id):
    service().delete_hypothesis(hypothesis_id)
    return {"deleted": hypothesis_id}


# ---------------------------------------------------------------- populations

@route("/populations/preview", "POST", limited=True)
def preview_population():
    return service().preview_population(body())


@route("/experiments/<experiment_id>/populations")
def list_populations(experiment_id):
    service().experiment(experiment_id)
    return listing("populations", {"experiment_id": experiment_id}, columns=(
        "id", "experiment_id", "name", "seed", "size", "hash", "synthetic", "created_at"))


@route("/experiments/<experiment_id>/populations", "POST", 201, limited=True)
def create_population(experiment_id):
    return service().create_population(experiment_id, body())


@route("/populations/<population_id>")
def get_population(population_id):
    return service().population(population_id)


@route("/populations/<population_id>/agents")
def get_agents(population_id):
    return service().agents(population_id, *paging(100, 1000))


# ---------------------------------------------------------------- scenarios, what-if

@route("/experiments/<experiment_id>/scenarios")
def list_scenarios(experiment_id):
    offset, limit = paging()
    items = service().scenarios(experiment_id)
    return {"items": items[offset:offset + limit], "total": len(items), "offset": offset,
            "limit": limit}


@route("/experiments/<experiment_id>/scenarios", "POST", 201)
def create_scenario(experiment_id):
    return service().create_scenario(experiment_id, body())


@route("/scenarios/<scenario_id>")
def get_scenario(scenario_id):
    return service().scenario(scenario_id)


@route("/scenarios/<scenario_id>", "PATCH")
def patch_scenario(scenario_id):
    return service().update_scenario(scenario_id, body())


@route("/scenarios/<scenario_id>", "DELETE")
def delete_scenario(scenario_id):
    service().delete_scenario(scenario_id)
    return {"deleted": scenario_id}


@route("/scenarios/<scenario_id>/branch", "POST", 201)
def branch_scenario(scenario_id):
    return service().branch_scenario(scenario_id, body())


@route("/scenarios/<scenario_id>/interventions", "POST", 201)
def add_intervention(scenario_id):
    return service().add_intervention(scenario_id, body())


@route("/interventions/<intervention_id>", "DELETE")
def delete_intervention(intervention_id):
    service().delete_intervention(intervention_id)
    return {"deleted": intervention_id}


@route("/experiments/<experiment_id>/sweeps", "POST", 201, limited=True)
def create_sweep(experiment_id):
    return service().sweep(experiment_id, body())


@route("/experiments/<experiment_id>/sensitivity")
def get_sensitivity(experiment_id):
    return service().sensitivity(experiment_id, request.args.get("metric"),
                                 request.args.get("reference_id"))


# ---------------------------------------------------------------- runs

@route("/experiments/<experiment_id>/runs")
def list_runs(experiment_id):
    return service().list_runs(experiment_id, *paging())


@route("/experiments/<experiment_id>/runs", "POST", 202, limited=True)
def create_runs(experiment_id):
    return {"runs": service().create_runs(experiment_id, body())}


@route("/runs/<run_id>")
def get_run(run_id):
    return service().run(run_id, detail=True)


@route("/runs/<run_id>/pause", "POST", 202)
def pause_run(run_id):
    return service().control_run(run_id, "pause")


@route("/runs/<run_id>/resume", "POST", 202, limited=True)
def resume_run(run_id):
    return service().control_run(run_id, "resume")


@route("/runs/<run_id>/cancel", "POST", 202)
def cancel_run(run_id):
    return service().control_run(run_id, "cancel")


@route("/runs/<run_id>/events")
def run_events(run_id):
    return service().events(run_id, query_int("cursor", 0, 0, 10**15),
                            query_int("limit", 500, 1, 2000))


@route("/runs/<run_id>/metrics")
def run_metrics(run_id):
    wanted = fmt("json", "csv")
    data = service().run_metrics(run_id, *paging(500, 1000))
    return csv_response(data["ticks"], run_id) if wanted == "csv" else data


# ---------------------------------------------------------------- comparison, decision, export

@route("/experiments/<experiment_id>/compare")
def compare(experiment_id):
    wanted = fmt("json", "csv")
    data = service().compare(experiment_id)
    return csv_response(exports.compare_rows(data), experiment_id) if wanted == "csv" else data


@route("/experiments/<experiment_id>/tournaments")
def list_tournaments(experiment_id):
    return service().tournaments(experiment_id, *paging())


@route("/experiments/<experiment_id>/tournaments", "POST", 201, limited=True)
def create_tournament(experiment_id):
    return service().create_tournament(experiment_id, body())


@route("/tournaments/<tournament_id>")
def get_tournament(tournament_id):
    wanted = fmt("json", "csv")
    data = service().tournament(tournament_id)
    return csv_response(exports.tournament_rows(data), tournament_id) if wanted == "csv" else data


@route("/experiments/<experiment_id>/reports")
def list_reports(experiment_id):
    service().experiment(experiment_id)
    return listing("reports", {"experiment_id": experiment_id},
                   columns=("id", "experiment_id", "tournament_id", "created_at"))


@route("/experiments/<experiment_id>/reports", "POST", 201, limited=True)
def create_report(experiment_id):
    return service().create_report(experiment_id, body())


@route("/reports/<report_id>")
def get_report(report_id):
    wanted = fmt("json", "md")
    data = service().report(report_id)
    if wanted == "md":
        return download(data["markdown"], "text/markdown", f"{report_id}.md")
    return data


@route("/experiments/<experiment_id>/export", limited=True)
def export_experiment(experiment_id):
    wanted = fmt("zip", "json", "csv")
    current = service()
    experiment = current.experiment(experiment_id)
    if wanted == "zip":
        return download(exports.bundle(current, experiment_id), "application/zip",
                        f"{experiment_id}.zip")
    if wanted == "csv":
        return csv_response([experiment], experiment_id)
    content = {"experiment": experiment, "scenarios": current.scenarios(experiment_id),
               "hypotheses": current.store.find("hypotheses", {"experiment_id": experiment_id})}
    return download(json.dumps(content, ensure_ascii=False, indent=2), "application/json",
                    f"{experiment_id}.json")


@route("/evidence/<evidence_id>")
def get_evidence(evidence_id):
    return service().evidence(evidence_id)
