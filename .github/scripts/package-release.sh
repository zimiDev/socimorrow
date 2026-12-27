#!/bin/sh
# Build a release archive: committed backend source and uv.lock plus the built
# frontend, with a SHA256SUMS file. Usage: package-release.sh VERSION OUT_DIR
# Run from the repository root after "npm run build".
set -eu
version="$1"
out="$2"
name="socimorrow-$version"
[ -f frontend/dist/index.html ] || { echo "build the frontend first" >&2; exit 1; }
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
mkdir -p "$stage/$name/frontend" "$out"
git archive HEAD -- backend locales docs .env.example LICENSE NOTICE README.md CHANGELOG.md \
  SECURITY.md ':(exclude)backend/tests' ':(exclude)backend/benchmarks' \
  ':(exclude)docs/screenshots' | tar -x -C "$stage/$name"
cp -R frontend/dist "$stage/$name/frontend/dist"
tar -czf "$out/$name.tar.gz" -C "$stage" "$name"
(cd "$out" && sha256sum "$name.tar.gz" > SHA256SUMS)
