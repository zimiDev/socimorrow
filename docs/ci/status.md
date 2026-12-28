# CI/CD status

## 2026-12-28: verified main-branch checks

Commit `8ba308410bb1082235579a7fe31cdddf573c1ea8` passed [CI run 52234244440](https://github.com/zimiDev/socimorrow/actions/runs/52234244440) (10/10 jobs: lint, dependency audit, backend core and legacy tests, frontend builds on Node 20/22, mocked and real-backend E2E, and linux/amd64 Docker build plus container smoke test). [CodeQL run 52234244370](https://github.com/zimiDev/socimorrow/actions/runs/52234244370) passed both Python and JavaScript/TypeScript analysis jobs. This is CI evidence for that exact commit, not a claim of a fresh production deployment, multi-tenant security or real-provider validation. Earlier status follows for historical context.

Updated 2026-12-27 against `zimiDev/socimorrow` and PR #12. Earlier local and billing-lock evidence is retained below.

## Summary

- **38 of the 39 failed runs are the account billing lock (no job ran a single step); the
  other is a Dependabot updater error. None is a code or workflow failure.**
- **The lock has since been lifted.** All 9 runs from 2026-12-26 17:56 UTC to the check
  succeeded, on `main` up to `dc4b050`.
- PR #12 is now pushed. [Initial CI](https://github.com/zimiDev/socimorrow/actions/runs/52070849785) passed all ten jobs, including the amd64 container smoke test. [Security follow-up](https://github.com/zimiDev/socimorrow/actions/runs/52072314256) reported no new CodeQL alerts; its paired CI caught a shutdown-response regression. A follow-up preserves the documented response without exposing arbitrary exception text. Check the [latest PR checks](https://github.com/zimiDev/socimorrow/pull/12/checks) before merging.

## Update 2026-12-27: pull request #12

The branch has since been pushed and opened as draft pull request #12. At `51dc3f5` all CI jobs
passed (lint, core and legacy tests, frontend builds, both E2E jobs, dependency audit, Docker
build and smoke test) and both CodeQL analyses ran, but the CodeQL results check failed with two
new alerts: `backend/app/lab/store.py` (SQL built from user input, high) and
`backend/app/api/lab.py` (exception text in a response, medium). Both have code changes made
after `51dc3f5`. At `b6e9435` (checked 2026-12-27 with `gh pr checks 12`) every check passed,
including the CodeQL results check, with no open alerts on the pull request ref; CI reported core
388 passed and 23 skipped, legacy 642 passed, mocked E2E 121 passed and real E2E 1 passed. The
sections below describe the state before the push.

## Failed runs (all of them, 2026-12-25 10:30 to 2026-12-26 12:45 UTC)

| Workflow | Failed | Cause |
|----------|--------|-------|
| CI | 25 | billing |
| CodeQL | 8 | billing |
| Build and push Docker image (tags v0.1.0, v0.1.1, v0.1.2) | 3 | billing |
| Publish interactive demo | 2 | billing |
| Dependabot Updates (`uv in /backend`, run 51949266836) | 1 | updater error |

Evidence for "billing": `gh api repos/zimiDev/socimorrow/actions/runs/<id>/jobs` shows
jobs with zero steps, and each job's check-run annotation
(`.../check-runs/<job id>/annotations`) reads *"The job was not started because your
account is locked due to a billing issue."* Examples: CI 51949673346, CodeQL 51949673350,
demo 51949673340, Docker 51947985440.

The Dependabot annotation only says *"The updater encountered one or more errors"*; the log
is in the repository's Dependency graph UI. Cause not determined.

Verified successful after the lock: CI 52055090534 and CodeQL 52055090516 (`main`,
`dc4b050`), demo publish 51986036846 (manual dispatch, `013edf1`).

Consequence of the lock still open: the Docker image runs for tags v0.1.0 to v0.1.2 never
ran, so no image was published by them.

## Workflows on this branch

| File | Jobs |
|------|------|
| `ci.yml` | lint (ruff syntax/undefined names, actionlint); core tests Python 3.11/3.12; full tests with legacy 3.11; frontend tests and build Node 20/22; e2e mocked; e2e against the real core backend; dependency audits; Docker build and smoke test |
| `codeql.yml` | unchanged |
| `demo-pages.yml` | also triggers on demo tests and its own file |
| `docker-image.yml` | unchanged; uses the extended smoke test |
| `release.yml` | new: on `v*.*.*`, tests, build, tarball + `SHA256SUMS` attached to the release |

## Verified locally

- `actionlint` (with shellcheck) on all workflows; `shellcheck` on the scripts;
  `ruff check --select E9,F63,F7,F82`; `docker compose config`.
- `npm run test:e2e:real` (1 passed) and `npm run test:e2e` (117 passed) in a fresh clone
  with the working tree copied over.
- Backend: core 368 passed, 23 skipped; with legacy 622 passed.
- `hadolint`: only the existing SC2046 warning (intentional word splitting) and an info.
- `act` is not installed, so no workflow was executed locally.

## Blocked

- Local Docker execution was blocked by the lack of a Docker daemon. The PR's remote amd64 build and smoke test subsequently passed. Deployment of the final release remains unverified.
- Final-commit CI and CodeQL must pass before merging; see the PR checks.

## Merge note

`main` on GitHub is ahead of this branch's base (`013edf1...dc4b050`: `Dockerfile`,
`CHANGELOG.md`, `README.md`). This branch's `Dockerfile` already copies `locales`;
resolve that overlap when merging.
