# Deployment

SociMorrow is a **single-operator** application: one login, one process, one SQLite
database. Run state lives in the server process, so run exactly one instance per data
directory. Do not offer it as a multi-user service.

## Local

Needs Node 20.19+ or 22.12+, [uv](https://docs.astral.sh/uv/) and Python 3.11 or 3.12
(uv can install Python). No API key is needed.

```bash
npm run setup     # npm ci (root and frontend) and uv sync (core backend)
npm run dev       # backend on 127.0.0.1:5001, UI on http://localhost:3000
```

`npm run serve` builds the UI and runs the production server (`serve.py`, one origin,
<http://127.0.0.1:3000>). It requires a login, so first:

```bash
cp .env.example .env    # then set SOCIMORROW_USERNAME and SOCIMORROW_PASSWORD
npm run serve
```

The optional legacy pipeline is described in [legacy.md](legacy.md).

## Docker Compose

```bash
cp .env.example .env    # set SOCIMORROW_USERNAME and SOCIMORROW_PASSWORD
docker compose up -d --build
docker compose ps       # "healthy" means /ready answers 200
```

The port is published on `127.0.0.1:3000` only. Data is kept in named volumes
(`socimorrow-lab-data` for the Decision Lab, `socimorrow-uploads` for the legacy
pipeline, `socimorrow-logs`). Logs are JSON (`docker compose logs`). Only `linux/amd64`
is supported.

## Release archive

Each `v*.*.*` tag attaches `socimorrow-<tag>.tar.gz` (backend source, `uv.lock` and the
built UI) and `SHA256SUMS` to the GitHub release. No Node is needed to run it:

```bash
sha256sum -c SHA256SUMS
tar -xzf socimorrow-v*.tar.gz && cd socimorrow-v*/
cp .env.example .env          # set the login
cd backend && uv sync --frozen --no-dev && uv run --no-sync python serve.py
```

## Reverse proxy and TLS

Basic authentication is only safe over HTTPS. Keep the app on loopback (or a private
network) and terminate TLS in a reverse proxy. For example, with Caddy:

```
socimorrow.example.com {
    reverse_proxy 127.0.0.1:3000
}
```

With nginx, pass the original host (`proxy_set_header Host $host;`) and allow large
uploads if you use the legacy pipeline (`client_max_body_size 50m;`).

Then tell the app its public name in `.env`:

```
TRUSTED_HOSTS=socimorrow.example.com
SOCIMORROW_ALLOWED_ORIGINS=https://socimorrow.example.com
```

Both matter: an unknown `Host` gets 403, and because TLS ends at the proxy, browser
writes are refused unless the `https` origin is listed.

The app does not read `X-Forwarded-For`. Behind a proxy all clients share one address,
so the rate limits (`RATE_LIMIT_EXPENSIVE`, `RATE_LIMIT_AUTH`) apply to them together:
repeated wrong passwords from anyone delay your next login attempt. Add rate limiting
or an IP allowlist at the proxy if it is reachable from the internet.

## Source offer (AGPL section 13)

Users who reach a modified version over a network must be offered its corresponding
source. Every page has a "Source code" link; set `SOCIMORROW_SOURCE_URL` (http or https)
to the source of what you deployed, ideally the exact tag or commit.

## Health, logs and shutdown

| Endpoint | Meaning |
|----------|---------|
| `GET /health` | liveness: the process answers |
| `GET /ready` | 200 when the engine imports, the data directory is writable, the database is reachable with its schema at head and (under `serve.py`) the UI is built; otherwise 503 with `reasons` |

Both work without a login. Restart on a failed `/health`; route traffic on `/ready`.

`LOG_FORMAT=json` writes one object per line (`ts`, `level`, `logger`, `message`, and
for requests `request_id`, `method`, `path`, `status`, `duration_ms`). Send
`X-Request-ID` (up to 64 letters, digits, `.`, `_`, `-`) to set the id; it is returned
in the response. Access lines contain no query strings, headers or bodies.

On SIGTERM or Ctrl+C the server stops taking requests, checkpoints active lab runs and
exits; they resume at the next start. `SHUTDOWN_TIMEOUT_SECONDS` (default 20) bounds
the wait; a run that cannot reach a tick boundary in time resumes from its last periodic
checkpoint. Give the supervisor a longer stop timeout (Compose: `stop_grace_period`;
systemd: `TimeoutStopSec`). After a hard kill, runs resume from the last checkpoint and
a run that never wrote one is marked failed.

## Storage location

By default the server writes under `backend/`. Set `SOCIMORROW_DATA_DIR` to an absolute
path to move all of it:

| Directory | Contents |
|-----------|----------|
| `$SOCIMORROW_DATA_DIR/data` | `lab.sqlite3`, `checkpoints/`, `events/` |
| `$SOCIMORROW_DATA_DIR/uploads` | legacy pipeline files |
| `$SOCIMORROW_DATA_DIR/logs` | log files |

`LAB_DB_PATH` (database file; `checkpoints/` and `events/` sit next to it) and `LOG_DIR`
override their part. Existing data is not moved for you. The Compose file mounts its
volumes at the default paths, so leave the variable unset there.

## Backups

Everything the Decision Lab stores is in the data directory (`backend/data`, or see
[Storage location](#storage-location)): `lab.sqlite3`, `checkpoints/` and `events/`. The legacy
pipeline also uses `backend/uploads`. Back up `.env` separately and protect it.

The simplest consistent backup is taken with the server stopped:

```bash
docker compose stop
docker compose run --rm --no-deps -T socimorrow tar -C /app/backend -cf - data uploads > backup.tar
docker compose start
```

Without Docker, stop the server and copy the two directories. Do not copy only
`lab.sqlite3` from a running server: recent writes are in `lab.sqlite3-wal`. For an
online database copy use SQLite's backup command
(`sqlite3 backend/data/lab.sqlite3 ".backup lab-backup.sqlite3"`).

To restore, stop the server, replace the directories and start again. With Compose:
`docker compose run --rm --no-deps -T socimorrow tar -C /app/backend -xf - < backup.tar`.

## Upgrades and migrations

1. Back up the data directory.
2. Update: `git pull && npm run setup` (local), or `docker compose up -d --build`.
3. Check `GET /ready`.

Database migrations are forward-only SQL files (`backend/app/lab/migrations`) applied
automatically at startup. An older version refuses a newer database (`/ready` reports
`database: MigrationError`), so to roll back, restore the backup taken in step 1.

A checkpoint can only be resumed by the engine version that wrote it. Let active runs
finish, or cancel them, before an upgrade that changes the engine version.
