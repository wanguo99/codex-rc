#!/usr/bin/env bash
set -euo pipefail
trap 'echo "::error file=scripts/build-image.sh,line=$LINENO::Failed at line $LINENO (exit $?)" >&2' ERR
cd "$(dirname "$0")/.."
cache=${RC_DOWNLOADS:-.local/builder}
export SQLITE_CACHE="$cache/sqlite"
mkdir -p "$cache"
ctx=$(mktemp -d)
log=$(mktemp)
trap 'rm -rf -- "$ctx" "$log"' EXIT
python=python-3.13.5.tar.gz
if [[ ! -f "$cache/$python" ]]; then
  curl --fail --location --retry 3 --proto '=https' \
    https://github.com/actions/python-versions/releases/download/3.13.5-15601068749/python-3.13.5-linux-22.04-x64.tar.gz \
    -o "$ctx/$python"
  echo "a2aab760500e82c7db3f15075b63121fc562d6ddd0ac45e09a2fdf3f67fa931b  $ctx/$python" | sha256sum -c -
  cp "$ctx/$python" "$cache/"
else
  echo "a2aab760500e82c7db3f15075b63121fc562d6ddd0ac45e09a2fdf3f67fa931b  $cache/$python" | sha256sum -c -
  cp "$cache/$python" "$ctx/"
fi
python3 -c 'import os,pathlib,runpy; runpy.run_path("scripts/build-portable-sqlite.py")["verified_source"](pathlib.Path(os.environ["SQLITE_CACHE"]))'
cp "$SQLITE_CACHE/sqlite-amalgamation-3540100.zip" scripts/build-portable-sqlite.py packaging/builder/Dockerfile "$ctx/"
# Keep CI annotations useful without copying arbitrary build logs into them.
if ! docker build --progress=plain --platform linux/amd64 --build-arg UBUNTU_MIRROR -t "${RC_IMAGE_TAG:-codex-rc-builder:local}" "$ctx" 2>&1 | tee "$log"; then
  line=$(sed -nE 's/^Dockerfile:([0-9]+).*/\1/p' "$log" | tail -1)
  reason=$(grep -Eo '429 Too Many Requests|401 Unauthorized|403 Forbidden|404 Not Found|no space left on device|Hash Sum mismatch|Unable to locate package [a-z0-9.+-]+|Temporary failure resolving|failed to resolve source metadata|failed to fetch anonymous token|failed to authorize|i/o timeout|does not have a Release file|NO_PUBKEY [A-F0-9]+' "$log" | tail -1 || true)
  echo "::error file=packaging/builder/Dockerfile,line=${line:-1}::Docker build failed: ${reason:-see build log}" >&2
  exit 1
fi
