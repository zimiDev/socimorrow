#!/bin/sh
# Start the image with dummy credentials and run lab_smoke.py against it
# (/health, /ready, UI, an offline experiment). No external calls are made.
set -eu
image="$1"
port="${SMOKE_PORT:-3000}"
name=socimorrow-smoke
trap 'docker rm -f "$name" >/dev/null 2>&1 || true' EXIT
export SOCIMORROW_USERNAME=ci SOCIMORROW_PASSWORD=ci-smoke-password-not-secret
docker run -d --name "$name" -p "127.0.0.1:$port:3000" \
  -e SOCIMORROW_USERNAME -e SOCIMORROW_PASSWORD "$image" >/dev/null
if ! python3 "$(dirname "$0")/lab_smoke.py" "http://127.0.0.1:$port"; then
  docker logs "$name"
  exit 1
fi
# SIGTERM must stop the server cleanly.
docker stop --time 30 "$name" >/dev/null
code=$(docker inspect -f '{{.State.ExitCode}}' "$name")
if [ "$code" != 0 ]; then
  docker logs "$name"
  echo "container exited with $code after SIGTERM"
  exit 1
fi
