#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
cache=.local/builder
mkdir -p "$cache"
ctx=$(mktemp -d)
trap 'rm -rf -- "$ctx"' EXIT
python=python-3.13.5.tar.gz
if [[ ! -f "$cache/$python" ]]; then
  curl --fail --location --retry 3 --proto '=https' \
    https://github.com/actions/python-versions/releases/download/3.13.5-15601068749/python-3.13.5-linux-22.04-x64.tar.gz \
    -o "$ctx/$python"
  echo "a2aab760500e82c7db3f15075b63121fc562d6ddd0ac45e09a2fdf3f67fa931b  $ctx/$python" | sha256sum -c -
  cp "$ctx/$python" "$cache/"
else
  cp "$cache/$python" "$ctx/"
fi
python3 -c 'import pathlib,runpy; runpy.run_path("scripts/build-portable-sqlite.py")["verified_source"](pathlib.Path(".local/sqlite-cache"))'
cp .local/sqlite-cache/sqlite-amalgamation-3540100.zip scripts/build-portable-sqlite.py packaging/builder/Dockerfile "$ctx/"
docker build --platform linux/amd64 --build-arg UBUNTU_MIRROR -t codex-rc-builder:local "$ctx"
