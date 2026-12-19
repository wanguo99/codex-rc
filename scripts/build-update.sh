#!/usr/bin/env bash
# Build from a clean checkout using the preceding trusted executable.
set -euo pipefail
umask 077
[[ $# == 4 ]] || { echo "Usage: build-update.sh PREVIOUS_EXECUTABLE SQLITE_LIBRARY PRIVATE_KEY NEW_OUTPUT_DIR" >&2; exit 2; }
previous=$(realpath -e "$1")
sqlite=$(realpath -e "$2")
key=$(realpath -e "$3")
out=$(realpath -m "$4")
cd "$(dirname "$0")/.."
py=${PYTHON:-.venv/bin/python}
commit=$(git rev-parse HEAD)
[[ -z $(git status --porcelain --untracked-files=no) && ! -e $out ]]
base=$("$previous" --package-info | "$py" -c 'import sys,json;print(json.load(sys.stdin)["commit"])')
git merge-base --is-ancestor "$base" "$commit"
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
"$previous" --export-public-assets "$tmp/previous"
VITE_CODEX_RC_BUILD="$commit" npm --prefix frontend run build
npm --prefix frontend run quality:budget
node frontend/scripts/prepare-portable-release.mjs "$tmp/previous" frontend/dist "$base" "$commit"
"$py" scripts/check-api-compat.py
"$py" scripts/build-platform-probe.py "$tmp/native" --candidate --sqlite-library "$sqlite"
candidate="$tmp/native/codex-rc-linux-amd64"
export PYTHONPATH="$PWD/backend${PYTHONPATH:+:$PYTHONPATH}"
"$py" -B scripts/portable-bundle-smoke.py "$candidate" --config-template examples/central.toml
"$py" -B scripts/portable-bundle-smoke.py "$previous" --replacement "$candidate" --manifest frontend/dist/portable-release.json
"$py" scripts/assemble-linux-release.py "$tmp/native" "$out"
"$py" scripts/binary-release.py "$out" --key "$key" --version "$(node -p 'require("./frontend/package.json").version')"
