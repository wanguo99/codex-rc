#!/usr/bin/env bash
# Rebuild the frozen Python service and test its backups with the Rust candidate.
# The optional builder layer contains exactly the five public Linux build wheels.
set -euo pipefail
source "$(dirname "$0")/rust_scratch.sh"
cd "$(dirname "$0")/.."
umask 077
[[ $(id -u) != 0 && $# == 2 ]] || {
  echo 'Usage: bash scripts/verify-rust-python-upgrade.sh image WHEEL_DIRECTORY | verify RUST_BINARY' >&2
  exit 2
}
base=codex-rc-rust-builder:1.101.0
parent=sha256:9972c2f76f80ba852e2500af519e2095a92c3c384acb5606a237b852cc31fff4
image=codex-rc-rust-builder:1.101.0-python
[[ $(docker image inspect --format '{{.Id}}' "$base") == "$parent" ]]
private=$(mktemp -d)
trap 'rm -r -- "$private"' EXIT
cat > "$private/checks" <<'CHECKS'
f3a22400bce1b0c701683820ac4f3b159cd301acab067c51c653e06961600597  altgraph-0.17.5-py2.py3-none-any.whl
81383611a09c1bc0b08b76e0fd5829d7c6824c65b27a6aee339da133f4233ea2  packaging-26.4-py3-none-any.whl
20709535dc4e30d19b1767097ce622f40e12c3112b88d084a1289d01f1183f1b  pyinstaller_hooks_contrib-2026.11-py3-none-any.whl
451a4ae14b719365bf1a2f0a99dae7b3463060061c3a394c70d5264cfb439528  pyinstaller-6.22.3-py3-none-manylinux2014_x86_64.whl
ca140b45d5325a9478f880e351484f62fef15f336462e449ca0c03c873d589c2  setuptools-84.2.1-py3-none-any.whl
CHECKS
if [[ $1 == image ]]; then
  if docker image inspect "$image" >/dev/null 2>&1; then
    echo "Refusing to overwrite $image" >&2
    exit 1
  fi
  mkdir -m700 -p "$private/context/wheels"
  while read -r digest file; do
    [[ -f $2/$file && ! -L $2/$file ]]
    cp -- "$2/$file" "$private/context/wheels/$file"
  done < "$private/checks"
  (cd "$private/context/wheels" && sha256sum -c --strict "$private/checks")
  printf 'FROM %s\nCOPY wheels/ /opt/rc-python-build/\n' "$base" > "$private/context/Dockerfile"
  chmod -R a+rX "$private/context"
  docker build --network none --pull=false --platform linux/amd64 --iidfile "$private/id" "$private/context"
  id=$(cat "$private/id")
elif [[ $1 == verify ]]; then
  id=$(docker image inspect --format '{{.Id}}' "$image")
else
  exit 2
fi
docker image inspect --format '{{json .RootFS.Layers}}' "$parent" "$id" |
  python3 -IB -c 'import json, sys
base, derived = map(json.loads, sys.stdin)
if derived[:-1] != base: raise SystemExit("Unexpected image parent")'
opts=(--rm --network none --read-only --pull never --platform linux/amd64
  --user "$(id -u):$(id -g)" --cap-drop=ALL --security-opt=no-new-privileges
  --mount "type=bind,src=$private/checks,dst=/checks,readonly"
  -e HOME=/r -e TMPDIR=/r -e TEMP=/r -e TMP=/r -e SQLITE_TMPDIR=/r -e PYTHONDONTWRITEBYTECODE=1)
docker run "${opts[@]}" -w /opt/rc-python-build "$id" sha256sum -c --strict /checks
if [[ $1 == image ]]; then
  if docker image inspect "$image" >/dev/null 2>&1; then exit 1; fi
  docker tag "$id" "$image"
  printf '%s %s\n' "$image" "$id"
  exit
fi

[[ -f $2 && ! -L $2 && -x $2 ]]
candidate=$(realpath -e "$2")
previous=ee625a36f66970bac240df47b4d9909e194d5e2a
git merge-base --is-ancestor "$previous" HEAD
# The stock packager uses Git for its build identity. Give it only a private
# snapshot and the reachable objects, never the development Git configuration.
job=$private/job
mkdir -m700 "$job"
git init --quiet --template= --initial-branch=fixture "$job/src"
printf '%s\n' "$previous" | git --no-replace-objects pack-objects --stdout --revs |
  git -C "$job/src" index-pack --stdin --strict > /dev/null
git -C "$job/src" update-ref HEAD "$previous"
git -C "$job/src" restore --source HEAD --staged --worktree -- .
docker run "${opts[@]}" -w /r/src \
  --mount "type=bind,src=$job,dst=/r" \
  --mount "type=bind,src=$PWD/.venv/lib/python3.13/site-packages,dst=/deps,readonly" \
  -e PIP_DISABLE_PIP_VERSION_CHECK=1 -e PIP_NO_INDEX=1 -e PIP_NO_CACHE_DIR=1 \
  -e npm_config_cache=/r/npm -e npm_config_offline=true -e VITE_CODEX_RC_BUILD="$previous" \
  "$id" bash -euc '
    umask 077
    python -m venv /r/venv
    export PATH=/r/venv/bin:$PATH PYTHONPATH=/deps
    python -m pip install --no-deps --find-links=/opt/rc-python-build -r requirements-package-probe.txt
    python -B - << "PY"
from importlib.metadata import version
from pathlib import Path
import sqlite3
if sqlite3.sqlite_version != "3.54.1":
    raise RuntimeError("Expected pinned SQLite")
for line in Path("requirements.lock").read_text().splitlines():
    if not line or line.startswith(("#", "--")) or "sys_platform" in line:
        continue
    package, expected = line.split("==")
    if version(package) != expected:
        raise RuntimeError(f"Wrong installed reference dependency: {package}")
PY
    cp -r /opt/rc-npm /r/npm
    npm --prefix frontend ci --offline --no-audit --no-fund
    npm --prefix frontend run build
    PYTHONPATH=/r/src/backend:/deps python -B scripts/build-platform-probe.py /r/native \
      --service --sqlite-library /opt/sqlite/libsqlite3.so.0
    git diff --exit-code HEAD
  '
python3 -IB - "$job/native" "$previous" <<'PY'
import hashlib, json, sys
from pathlib import Path

root = Path(sys.argv[1])
report = json.loads((root / "evidence.json").read_bytes())
with (root / "codex-rc").open("rb") as stream:
    sha = hashlib.file_digest(stream, "sha256").hexdigest()
if not (report["commit"] == sys.argv[2] and report["packageSha256"] == sha
        and report["trackedSourceModified"] is False and report["maintenanceExitStatus"] is True):
    raise SystemExit("Invalid Python predecessor")
PY
mkdir -m700 "$private/run"
docker run "${opts[@]}" -w /r --mount "type=bind,src=$private/run,dst=/r" \
  --mount "type=bind,src=$job/native/codex-rc,dst=/previous,readonly" \
  --mount "type=bind,src=$candidate,dst=/candidate,readonly" \
  --mount "type=bind,src=$PWD/backend,dst=/work/backend,readonly" \
  --mount "type=bind,src=$PWD/scripts,dst=/work/scripts,readonly" \
  --mount "type=bind,src=$PWD/.venv/lib/python3.13/site-packages,dst=/deps,readonly" \
  -e PYTHONPATH=/work/backend:/work/scripts:/deps \
  "$id" python -B /work/scripts/rust_upgrade_rehearsal.py --replacement /candidate --previous /previous
