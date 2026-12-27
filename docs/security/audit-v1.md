# Security audit v1

Date: 2026-12-26. Base: branch `feature/independent-decision-lab` at `6535ab0`.

## Scope and method

In scope: `backend/**` (engine, lab, providers, API, `security.py`, legacy gate, `serve.py`,
`run.py`, configuration), `Dockerfile`, `docker-compose.yml`.
Not audited: the frontend (changing at the time), `backend/benchmarks/**`, and the internals of
the optional legacy pipeline beyond its gate, subprocess use and upload caps.

Method: manual code review; probes against the Flask test client with a temporary database and
mock HTTP transports (no real provider, no real data); `pip-audit` and `npm audit`; a regression
test for every fix, run against the base commit to confirm it failed there. This was an internal
code audit, not a penetration test of a deployed instance.

## Threat model

SociMorrow is a **single-operator** application. **It is not multi-tenant.** There is one shared
login; whoever passes it can read, change, export and delete every workspace and run, and can
spend the configured provider budget. Workspaces organise data; they are not a security boundary.

| | |
| --- | --- |
| Protected | Provider API keys, experiment data, uploaded documents (legacy), provider spend, the host |
| Trusted | The operator, the server environment and `.env`, the host and its filesystem |
| Untrusted | Network clients without the login, web pages open in the operator's browser, language-model output, simulated agent text, uploaded documents |

Agents have **no tools**: an agent decision is an action from `post`, `reply`, `endorse`,
`ignore`, a stance and a text. Nothing in the engine or lab can run a shell, open a socket on an
agent's behalf or write a file named by model output. The only subprocess in the core runtime is
a fixed `git rev-parse HEAD` for the run manifest.

## Findings

Test names are in `backend/tests/security/` unless a path is given.

| ID | Severity | Component | Finding | Status | Test |
| --- | --- | --- | --- | --- | --- |
| S1 | Medium | `security.py` | The failed-login limit checked and counted in two steps: 40 parallel guesses all got through a limit of 10. | Fixed: one locked step | `test_parallel_password_guesses_are_limited` |
| S2 | Medium | `run.py`, `runtime.py` | The development server listened on any address with no login, and allowed the Werkzeug debugger there. | Fixed: refused unless loopback; `SOCIMORROW_ALLOW_UNAUTHENTICATED=true` overrides the login rule, never the debugger rule | `test_dev_server_refuses_to_listen_without_a_login`, `test_run_py_applies_the_bind_guard` |
| S3 | Medium | `lab/llm_policy.py`, `lab/runs.py` | Retries and JSON repair were not counted against the run budget (a limit of 5 calls sent 10, up to 6 per decision possible); tokens of rejected replies were not charged. | Fixed: budget checked before every request | `test_run_call_budget_covers_retries_and_repairs`, `test_run_token_budget_counts_rejected_replies` |
| S4 | Low | `lab/services.py` | Concurrent run creation exceeded `LAB_MAX_QUEUED_RUNS` (cap 6, 25 queued). | Fixed: count inside the write transaction | `test_concurrent_requests_cannot_exceed_the_run_queue` |
| S5 | Low | `lab/store.py` | One SQLite connection was kept for every thread that ever served a request; the threaded development server would run out of file handles. | Fixed: dead threads' connections are closed | `test_request_threads_do_not_accumulate_database_connections` |
| S6 | Low | `lab/runs.py` | A cancel arriving just as a pausing run stopped was accepted and then lost. | Fixed | `test_cancel_arriving_while_a_run_is_pausing_is_not_lost` |
| S7 | Low | `api/lab.py` | Deeply nested JSON returned 500. | Fixed: 400 | `test_deeply_nested_json_is_a_client_error` |
| S8 | Low | `lab/models.py` | Lone Unicode surrogates returned 500. | Fixed: 400 | `test_lone_surrogates_are_refused` |
| S9 | Low | `engine/network.py` | A denormal edge probability returned 500. | Fixed | `test_denormal_edge_probability_does_not_crash` |
| S10 | Low | `providers/ssrf.py` | A metadata address written in the NAT64 prefix was accepted (only the operator can set base URLs). | Fixed | `test_metadata_and_odd_base_urls_are_refused` |
| S11 | Low | `lab/report.py`, `lab/exports.py` | `~~~` in a title or question could open a code block in the Markdown report; scenario names were raw in `limitations.md`. | Fixed: escaped | `test_report_markdown_escapes_block_and_html_syntax`, `test_export_limitations_escape_scenario_names` |

### Checked, no change needed

| ID | Topic | Result | Status | Test |
| --- | --- | --- | --- | --- |
| C1 | Path traversal (ids, checkpoints, event logs, zip entries) | Ids are full-matched; only server ids become file names. `LAB_DB_PATH` is operator configuration. | Not applicable | `test_path_like_ids_are_refused`, `test_run_files_cannot_leave_the_data_directory`, `test_export_entry_names_and_text_are_inert` |
| C2 | SQL injection, `ORDER BY`/`LIMIT` | Values are bound; identifiers are checked against the schema; no `LIKE`. | Not applicable | `test_sql_text_is_data` |
| C3 | Authentication coverage | Every `/api/lab` route needs the login when one is set; constant-time comparison. `/health` and static `/demo/` are public. | Not applicable | `test_every_lab_route_requires_the_login` |
| C4 | Host, Origin, CORS | Unknown hosts (DNS rebinding) and foreign origins refused; wildcard CORS rejected. | Not applicable | `test_foreign_host_and_origin_are_refused`, `test_wildcard_cors_is_rejected` |
| C5 | `serve.py` without credentials | Always refuses, on every address; no override. | Not applicable | `test_production_server_requires_a_login` |
| C6 | SSRF via redirects or request input | Redirects are not followed; the API accepts no URL or key. | Not applicable | `test_provider_redirects_are_not_followed`, `test_clients_cannot_choose_the_provider_address_or_key` |
| C7 | Secrets in responses, exports, logs, files | A sentinel key appeared nowhere, including when the provider rejected it and echoed it. | Not applicable | `test_secrets_reach_no_response_export_log_or_file` |
| C8 | Model output and prompt injection | Schema-validated, extra fields and unknown actions fall back to rules; text capped; feed quoted as data. | Not applicable | `test_model_output_cannot_add_actions_or_fields`, `test_feed_text_is_quoted_data` |
| C9 | XSS and CSV injection | API data is JSON with `nosniff`; downloads are attachments; formula cells are neutralised. | Not applicable | `test_api_answers_are_json_and_not_sniffable` |
| C10 | Deserialization, command injection, agent tools | JSON only (versioned checkpoints); no pickle, `eval` or shell; no archive import. | Not applicable | `test_no_unsafe_deserialization_or_agent_side_effects` |
| C11 | Request and page size limits | 256 KiB lab bodies; bounded pages, agents and population parameters. | Not applicable | `test_oversized_body_is_refused`, `test_page_sizes_are_bounded`, `test_population_size_is_bounded` |
| C12 | Legacy upload caps and gate | Type, size, page and text caps enforced when enabled; routes answer 503 when disabled. | Not applicable | `tests/test_hardening.py::test_upload_size_page_and_text_caps` |
| C13 | Dependencies | `pip-audit` core: none known. `npm audit` (root, frontend): 0. Legacy extra: none beyond the 19 accepted in `.github/pip-audit-ignore.txt`. | Not applicable | CI job `Dependency audit` |

### Accepted risks

| ID | Severity | Risk and reason |
| --- | --- | --- |
| A1 | Low | Provider host names are resolved only at validation, so DNS rebinding is possible. Only the operator sets base URLs. |
| A2 | Low | `https` base URLs may point at private networks, so that local and LAN model servers work. |
| A3 | Medium | Rate limits are in memory and keyed on the peer address. Behind a reverse proxy all clients share one bucket, so someone guessing passwords can also lock the operator out for a while. Limit per client at the proxy. |
| A4 | Medium | No quota on workspaces, experiments, stored runs or event-log disk use, and a zip export is built in memory. Single operator; monitor the disk. |
| A5 | Low | Some CPU-heavy work has no rate limit (creating an experiment from a template, comparison, sensitivity). Tournaments are limited but can use up to 5000 bootstrap iterations each. |
| A6 | Low | A run can overshoot its token or cost budget by the requests already in flight. A report narrative is outside run budgets (one rate-limited request). |
| A7 | Low | Prompt injection through scenario or agent text can still sway what a simulated agent says. It cannot trigger anything outside the simulation. |
| A8 | Medium | HTTP Basic with one password; no TLS, logout or password rules in the application. Terminate TLS at a proxy and use a long random password. |
| A9 | Low | The database, checkpoints and event logs are unencrypted and use the process umask. |
| A10 | Medium | Legacy extra: 19 advisories that upstream pins prevent fixing, and a report agent that reads uploaded text with a language model. Leave it disabled unless needed. |
| A11 | Low | Container base images are pinned by tag, not digest. |

## Deployment hardening

1. Keep the default binding. `docker-compose.yml` publishes `127.0.0.1:3000` only.
2. For remote access put an HTTPS reverse proxy (or a VPN or SSH tunnel) in front. Never send the
   login over plain HTTP across a network.
3. Set `SOCIMORROW_USERNAME` and a long random `SOCIMORROW_PASSWORD`. Do not set
   `SOCIMORROW_ALLOW_UNAUTHENTICATED` on a reachable host.
4. Set `TRUSTED_HOSTS` to the public host names and `SOCIMORROW_ALLOWED_ORIGINS` to the public
   origin. Leave `FLASK_DEBUG` unset.
5. Add per-client rate limits and a request size limit at the proxy; keep `RATE_LIMIT_*` on.
6. Set `LAB_MAX_LLM_CALLS`, `LAB_MAX_TOKENS`, and `LAB_MAX_COST` with prices, and also a spending
   limit in the provider's console. Use a dedicated, revocable API key.
7. Keep `.env` readable by the service account only (`chmod 600`); never bake it into an image.
8. Run one server process per database. Back up the data volume and watch its size.
9. Optionally add `security_opt: ["no-new-privileges:true"]` and `cap_drop: [ALL]` to the compose
   service (not verified here), and pin base images by digest.
10. Keep dependencies current and the legacy extra off.

## Code scanning alerts on legacy modules, 2026-12-27

CodeQL alerts open on `main`; line numbers are those of `main`. "Exploitable" means reachable by a
request before this change, after the v0.1.2 identifier guards. Regression tests are in
`backend/tests/test_code_scanning.py`. The alerts close only after CodeQL has scanned the change.

| Alert | Rule | Location | Exploitable before? | Fix |
| --- | --- | --- | --- | --- |
| 25, 26 | py/path-injection | `api/report.py:785,791` | No. The id guard and `safe_id_path` refuse bad report ids; the section index is an integer. | The `ReportManager` path helpers build the whole path with `safe_id_path`. |
| 27–32 | py/path-injection | `services/report_agent.py:2587–2690` | No. The report id was validated before the legacy flat files were touched. | Flat file paths use `safe_join`. |
| 33, 34 | py/path-injection | `api/simulation.py:1423,1430` | No. The script name must be in a fixed list. | `safe_join` after the list check. |
| 35, 36 | py/path-injection | `api/simulation.py:2181,2254` | No. The guard allows only `twitter` or `reddit` as platform and validates the id. | The database path is built with `safe_id_path`. |
| 37 | py/path-injection | `models/task.py:147` | No. Task ids must be UUIDs. | `_load` takes a file name and joins it with `safe_join`. |
| 24 | py/clear-text-logging-sensitive-data | `services/oasis_profile_generator.py:1100` | Yes, to the server log: generated bio, persona, age, gender, MBTI and country were printed. | Only the entity name and type are printed. |
| 1 | py/stack-trace-exposure | `api/analytics.py:22` | No. Only `PublicError` text. | Responses read `public_message`. |
| 2 | py/stack-trace-exposure | `api/graph.py:136` | No. Only upload rejection reasons written by us. | Same. |
| 3, 4, 6, 7 | py/stack-trace-exposure | `api/graph.py:218,269,885,1004` | No. `GraphInUseError` text is ours. | Same. |
| 5 | py/stack-trace-exposure | `api/graph.py:490` | No. `LLMResponseError` text is ours. | Same. |
| 8–10, 16, 17, 19, 21, 23 | py/stack-trace-exposure | `api/simulation.py`, `except ValueError` handlers | Yes, limited. The text of any `ValueError`, including library ones, was returned. | Our own errors are now `PublicError`; other text is logged and replaced by a generic message. |
| 11, 12 | py/stack-trace-exposure | `api/simulation.py:1669,1687` | Yes, limited. Any failure while stopping the old simulation was returned. | Generic message, details logged. |
| 13–15 | py/stack-trace-exposure | `api/simulation.py:1663,1864,1871` | No. Stop-pending and not-found text is ours. | Responses read `public_message`. |
| 18, 20, 22 | py/stack-trace-exposure | `api/simulation.py:2421,2556,2656` | No in practice. The timeouts come from our own IPC client. | The message states only the requested timeout. |
| 39 | js/identity-replacement | `Step4Report.vue:823` | No security impact. The replacement changed nothing. | Removed; output is unchanged. |

`safe_join` now returns a normalised path after a prefix check (and keeps the symlink check), which is
the form CodeQL recognises. An unsafe path that reaches `internal_error_response` answers 400.
