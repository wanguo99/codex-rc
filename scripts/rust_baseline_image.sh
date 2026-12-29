#!/usr/bin/env bash
# Extend the pinned Linux builder with only the two missing, locked public npm
# payloads. Source, credentials, local settings and the npm index stay outside.
set -euo pipefail
source "$(dirname "$0")/rust_scratch.sh"
umask 077
[[ $(id -u) != 0 && $# == 2 ]] || { echo "Usage: bash $0 RC1_FRONTEND VERIFIED_TARBALL_DIR" >&2; exit 2; }
scripts=$(realpath -e "$(dirname "$0")")
frontend=$(realpath -e "$1")
tarballs=$(realpath -e "$2")
base=codex-rc-rust-builder:1.101.0
expected=sha256:9972c2f76f80ba852e2500af519e2095a92c3c384acb5606a237b852cc31fff4
target=codex-rc-rust-builder:1.101.0-rc1
work=$(mktemp -d)
trap 'rm -r -- "$work"' EXIT
mkdir "$work"/{ctx,home,job}
export HOME="$work/home" DOCKER_CONFIG="$work/home/.docker"
export TMPDIR="$work/job" TMP="$work/job" TEMP="$work/job"
[[ $(docker image inspect --format '{{.Id}}' "$base") == "$expected" ]] || exit 1
if docker image inspect "$target" >/dev/null 2>&1; then
  echo "Refusing to overwrite $target" >&2
  exit 1
fi
python3 -IB - "$scripts" "$frontend" "$tarballs" "$work/ctx" <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import rust_baseline_cache as cache
web, folder, ctx = map(Path, sys.argv[2:])
packages = cache.read_lock(web / "package-lock.json", cache.RC1_LOCK)
items = [p for p in packages if p["location"] in {"node_modules/terser", "node_modules/vite"}]
cache.require(len(items) == 2, "Unexpected dependency set")
files = cache.supplied(items, cache.directory(folder))
for item in items:
    key = item["integrity"]
    content = cache.read_file(files[key])
    cache.require(cache.integrity(content) == key, "Dependency changed during preparation")
    dest = cache.blob_path(ctx / "npm", key)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("xb") as out:
        out.write(content)
PY
printf 'FROM %s\nCOPY npm/ /opt/rc-npm/\n' "$base" > "$work/ctx/Dockerfile"
chmod -R a+rX "$work/ctx"
docker build --network none --pull=false --platform linux/amd64 --iidfile "$work/id" "$work/ctx"
image=$(cat "$work/id")
[[ $(docker image inspect --format '{{.Id}}' "$base") == "$expected" ]]
docker image inspect --format '{{json .RootFS.Layers}}' "$expected" "$image" |
  python3 -IB -c 'import json, sys
base, derived = map(json.loads, sys.stdin)
if derived[:-1] != base: raise SystemExit("Unexpected image parent")'
docker run --rm --read-only --network none --pull never --platform linux/amd64 \
  --user "$(id -u):$(id -g)" --security-opt=no-new-privileges --cap-drop=ALL \
  --mount "type=bind,src=$work/job,dst=/r" --mount "type=bind,src=$frontend/package-lock.json,dst=/in/package-lock.json,readonly" \
  --mount "type=bind,src=$frontend/package.json,dst=/in/package.json,readonly" \
  --mount "type=bind,src=$scripts/rust_baseline_cache.py,dst=/tools/cache.py,readonly" \
  -e HOME=/r -e TMPDIR=/r -e TEMP=/r -e TMP=/r -w /r "$image" bash -euc '
  umask 077
  python -IB /tools/cache.py --cache /opt/rc-npm --lockfile /in/package-lock.json --scope linux-x64 > report.json
  python -IB -c "import json; print(json.load(open(\"report.json\"))[\"linuxX64\"])"
  mkdir frontend
  cp /in/package{,-lock}.json frontend/
  cp -r /opt/rc-npm npm
  npm --prefix frontend ci --offline --ignore-scripts --no-fund --no-audit --cache /r/npm
'
if docker image inspect "$target" >/dev/null 2>&1; then exit 1; fi
docker tag "$image" "$target"
printf '%s %s\n' "$target" "$image"
