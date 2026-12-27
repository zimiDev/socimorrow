"""One small LLM-policy experiment against the OpenAI-compatible endpoint in the repo .env,
and the same experiment with the rule policy. Spends real quota.

    cd backend && uv run python benchmarks/llm_bench.py --yes

LLM outputs are nondeterministic. The API key is never printed or stored.
"""

from __future__ import annotations

import argparse
import threading
import time
from urllib.parse import urlsplit

import httpx
import lab_fixture
from common import REPO, meta, percentiles, scratch, write
from dotenv import dotenv_values

AGENTS, TICKS, REPLICATES, CONCURRENCY = 12, 4, 2, 2
MAX_CALLS, MAX_TOKENS = 80, 60_000


class Both:
    """Budget hook enforcing the suite-wide cap and the lab's per-run budget, if it passes one."""

    def __init__(self, *hooks) -> None:
        self.hooks = [h for h in hooks if h]

    def check_call(self) -> None:
        for hook in self.hooks:
            hook.check_call()

    def charge(self, *spent) -> None:
        for hook in self.hooks:
            hook.charge(*spent)


class Recorder(httpx.HTTPTransport):
    """Records status, finish reason and token counts of each HTTP response; nothing else."""

    def __init__(self) -> None:
        super().__init__()
        self.responses: list[dict] = []
        self._lock = threading.Lock()

    def handle_request(self, request):
        response = super().handle_request(request)
        response.read()
        row = {"status": response.status_code}
        try:
            body = response.json()
            if isinstance(body, list):
                body = body[0]
            if error := body.get("error"):
                row["error_status"] = str(error.get("status") or error.get("code"))[:40]
            usage = body.get("usage") or {}
            row.update({k: usage[k] for k in ("prompt_tokens", "completion_tokens", "total_tokens") if k in usage})
            if choices := body.get("choices"):
                row["finish_reason"] = choices[0].get("finish_reason")
                row["empty_content"] = not (choices[0].get("message") or {}).get("content")
        except (ValueError, AttributeError, IndexError, KeyError):
            pass
        with self._lock:
            self.responses.append(row)
        return response


def run(label: str, agent_policy: str, factory) -> dict:
    path = scratch(f"llm-{label}")
    from app.lab.models import LabSettings
    from app.lab.services import LabService

    service = LabService(LabSettings(db_path=str(path / "lab.sqlite3"), max_concurrent_runs=CONCURRENCY),
                         provider_factory=factory)
    workspace = service.create_workspace({"name": "bench"})
    experiment_id = service.create_experiment({
        "workspace_id": workspace["id"], "title": "LLM benchmark", "research_question": "Synthetic",
        "decision_objective": "Synthetic", "config": {"ticks": TICKS, "topic": "a four-day work week"},
        "budget": {"max_llm_calls": MAX_CALLS, "max_tokens": MAX_TOKENS, "max_wall_seconds": 600}})["id"]
    service.create_population(experiment_id, {"template": "general_public", "size": AGENTS, "seed": 1})
    name, baseline, steps = lab_fixture.SCENARIOS[0]
    service.create_scenario(experiment_id, {"name": name, "baseline": baseline, "interventions": steps})
    started = time.perf_counter()
    service.create_runs(experiment_id, {"replicates": REPLICATES, "agent_policy": agent_policy})
    lab_fixture.wait(service, experiment_id, timeout=900)
    wall = time.perf_counter() - started
    runs = []
    for found in service.store.find("runs", {"experiment_id": experiment_id}, order="replicate"):
        summary = found["summary"] or {}
        runs.append({"replicate": found["replicate"], "seed": found["seed"], "status": found["status"],
                     "error": found["error"], "fallbacks": (found["usage"] or {}).get("fallbacks"),
                     "usage": (found["usage"] or {}).get("totals"),
                     "totals": summary.get("totals"),
                     "final_mean_opinion": (summary.get("final") or {}).get("mean_opinion")})
    service.close()
    return {"agent_policy": agent_policy, "wall_s": round(wall, 3), "runs": runs}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--yes", action="store_true", help="confirm that real API quota may be spent")
    if not parser.parse_args().yes:
        raise SystemExit("this suite spends API quota; pass --yes")
    info = meta()
    env = {k: v for k, v in dotenv_values(REPO / ".env").items() if v}
    if not env.get("LLM_API_KEY"):
        raise SystemExit("BLOCKED: no LLM_API_KEY in .env")
    env["SOCIMORROW_PROVIDER"] = "openai"
    priced = bool(env.get("SOCIMORROW_PRICES") or env.get("LLM_PRICE_INPUT_PER_MTOK"))

    from app.providers import Budget, UsageLedger, build_provider

    recorder, budget, ledger = Recorder(), Budget(max_calls=MAX_CALLS, max_tokens=MAX_TOKENS), UsageLedger()

    class Tee(UsageLedger):
        def __init__(self, run_ledger) -> None:
            self.run_ledger = run_ledger

        def record(self, **fields) -> None:
            ledger.record(**fields)
            self.run_ledger.record(**fields)

        def aggregate(self):
            return self.run_ledger.aggregate()

        def records(self):
            return self.run_ledger.records()

    def factory(config=None, **runtime):
        runtime["ledger"] = Tee(runtime.get("ledger") or UsageLedger())
        runtime["budget"] = Both(budget, runtime.get("budget"))
        return build_provider({"max_concurrency": CONCURRENCY, **(config or {})}, env=env,
                              transport=recorder, **runtime)

    model = env.get("LLM_MODEL_NAME")
    llm = run("llm", "llm", factory)
    rule = run("rule", "rule", factory)
    totals = ledger.aggregate()["totals"]
    records = ledger.records()
    errors: dict = {}
    for record in records:
        if not record["ok"]:
            errors[record["error_type"]] = errors.get(record["error_type"], 0) + 1
    ok = [r for r in records if r["ok"]]
    statuses: dict = {}
    for response in recorder.responses:
        statuses[str(response["status"])] = statuses.get(str(response["status"]), 0) + 1
    decisions = sum((r["usage"] or {}).get("calls", 0) for r in llm["runs"])
    write("llm", info, {
        "note": "LLM outputs are nondeterministic; one small sample, not a latency or quality benchmark.",
        "status": "OK" if ok and all(r["status"] == "completed" for r in llm["runs"]) else "FAILED",
        "provider": "openai (OpenAI-compatible)", "model": model,
        "base_url_host": urlsplit(env.get("LLM_BASE_URL", "")).hostname,
        "shape": {"agents": AGENTS, "ticks": TICKS, "scenarios": 1, "replicates": REPLICATES,
                  "run_concurrency": CONCURRENCY, "provider_concurrency": CONCURRENCY},
        "budget": {"max_llm_calls": MAX_CALLS, "max_tokens": MAX_TOKENS},
        "provider_requests": len(records), "provider_requests_ok": len(ok), "errors_by_type": errors,
        "http_statuses": statuses, "requests_in_run_usage": decisions,
        "prompt_tokens": totals["prompt_tokens"], "completion_tokens": totals["completion_tokens"],
        "total_tokens_reported_by_api": sum(r.get("total_tokens", 0) for r in recorder.responses),
        "latency_successful_requests": percentiles([r["latency_s"] for r in ok]) if ok else None,
        "cost": totals["cost"] if priced else None,
        "cost_note": None if priced else "no price configured for this model; cost not computed",
        "responses": recorder.responses, "llm": llm, "rule": rule,
    }, secrets=(env.get("LLM_API_KEY"), env.get("ZEP_API_KEY")))


if __name__ == "__main__":
    main()
