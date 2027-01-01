#!/usr/bin/env bash
# Batch small Rust development checks on a private loopback network.
# All inputs are read-only except Cargo's build cache. No host home or Docker socket.
set -euo pipefail
source "$(dirname "$0")/rust_scratch.sh"
umask 077
cd "$(dirname "$0")/.."
[[ $(id -u) != 0 && $# -gt 0 ]] || { echo 'Use a non-root account and pass test names.' >&2; exit 2; }
image=codex-rc-rust-builder:1.101.0
id=$(docker image inspect --format '{{.Id}}' "$image")
dist=frontend/dist
if [[ -f .local/verify/src/frontend/dist/index.html ]]; then dist=.local/verify/src/frontend/dist; fi
binary=rust/target/debug/codex-rc
selected_binary=0
reference=
while [[ ${1:-} == --dist || ${1:-} == --binary || ${1:-} == --reference ]]; do
  [[ $# -ge 3 && -n $2 ]] || exit 2
  case $1 in
    --dist) dist=$2 ;;
    --binary) binary=$2; selected_binary=1 ;;
    --reference) reference=$2 ;;
  esac
  shift 2
done
[[ -f "$dist/index.html" ]] || { echo 'Pass --dist with a stock workbench build.' >&2; exit 2; }
for token in "$@"; do
  [[ $token =~ ^[a-zA-Z0-9_.:-]+$ && $token != -* && $token != *..* ]] || exit 2
done
private=$(mktemp -d)
trap 'rm -r -- "$private"' EXIT
mkdir "$private/scratch"
if [[ -n $reference ]]; then
  # Compare a pinned main snapshot with the local Rust implementation without
  # checking out another branch or replacing the frozen reference files.
  [[ $1 != cargo && $1 != push && $reference =~ ^[0-9a-f]{40}$ ]] || exit 2
  git merge-base --is-ancestor "$reference" refs/remotes/origin/main
  mkdir "$private/reference"
  paths=(backend tests docs/api-v2.json docs/events-v2.json)
  if [[ $1 == unit ]]; then
    for name in "${@:2}"; do
      case ${name#scripts.} in
        test_rust_previous_commit|test_rust_previous_commit.*) paths+=(docs/releases/v0.0.5.md); break ;;
      esac
    done
  fi
  git archive "$reference" -- "${paths[@]}" |
    tar -xf - -C "$private/reference"
  printf 'Python reference %s\n' "$reference"
fi
printf 'root:x:0:0:root:/root:/bin/bash\nfixture:x:%s:%s:fixture:/r/home:/bin/bash\nnobody:x:65534:65534::/:/bin/false\n' \
    "$(id -u)" "$(id -g)" > "$private/passwd"
opts=(--rm --read-only -e CARGO_HOME=/r/cargo -e TMPDIR=/r -e TMP=/r -e TEMP=/r --mount "type=bind,src=$private/scratch,dst=/r"
  --pull never --network none --user "$(id -u):$(id -g)" --cap-drop=ALL
  --security-opt=no-new-privileges -e HOME=/r/home -w /work/src
  --mount "type=bind,src=$private/passwd,dst=/etc/passwd,readonly"
  --mount "type=bind,src=$(realpath "$dist"),dst=/work/src/frontend/dist,readonly")
if [[ $1 == cargo ]]; then
  shift
  mkdir -p rust/target
  opts+=(-e CARGO_NET_OFFLINE=true -e CARGO_BUILD_JOBS=8
    --mount "type=bind,src=$PWD/rust,dst=/work/src/rust,readonly"
    --mount "type=bind,src=$PWD/rust/target,dst=/work/src/rust/target")
  if [[ " $* " == *" release-vectors "* || " $* " == *" release-chain "* || " $* " == *" personal-import "* ]]; then
    opts+=(--mount "type=bind,src=$PWD/LICENSE,dst=/work/src/LICENSE,readonly"
      --mount "type=bind,src=$PWD/examples/linux/codex-rc.service,dst=/work/src/examples/linux/codex-rc.service,readonly"
      --mount "type=bind,src=$(realpath .venv/lib/python3.13/site-packages),dst=/deps,readonly"
      --mount "type=bind,src=$PWD/scripts,dst=/work/src/scripts,readonly" --mount "type=bind,src=$PWD/backend,dst=/work/src/backend,readonly" \
      --mount "type=bind,src=$PWD/tests,dst=/work/src/tests,readonly" -e PYTHONPATH=/work/src/scripts:/work/src/backend:/work/src/tests:/deps)
  fi
  if [[ " $* " == *" release-journal "* ]]; then
    # Synthetic journald/systemd are only mounted into the private test namespace.
    install -m 700 scripts/test_rust_release_journal.sh "$private/synthetic.sh"
    for path in /work/synthetic.sh /usr/bin/systemctl /usr/bin/journalctl; do
      opts+=(--mount "type=bind,src=$private/synthetic.sh,dst=$path,readonly")
    done
  fi
  for f in examples/rust-rc.toml scripts/github-release.pub; do
    opts+=(--mount "type=bind,src=$PWD/$f,dst=/work/src/$f,readonly")
  done
  for f in package.json package-lock.json; do
    opts+=(--mount "type=bind,src=$PWD/frontend/$f,dst=/work/src/frontend/$f,readonly")
  done
  docker run "${opts[@]}" "$id" bash -euc '
    mkdir -m 700 /r/home
    sha256sum -c /opt/rc-locks
    cd rust
    for t in "$@"; do
      case $t in
        fmt) cargo fmt --check ;;
        clippy) cargo clippy --locked --all-targets -- -D warnings ;;
        build) cargo build --locked ;;
        all) cargo test --locked ;;
        release-vectors|release-journal|release-chain|personal-import)
          cargo test --locked --no-run --message-format=json-render-diagnostics > /r/cargo-tests.jsonl
          python -IB -c "
import json,shutil
from pathlib import Path
out=Path(\"/r/codex-rc-release-test\")
(binary,)=[row[\"executable\"] for row in map(json.loads, Path(\"/r/cargo-tests.jsonl\").read_bytes().splitlines())
            if row.get(\"executable\") and row[\"profile\"][\"test\"] and row[\"target\"][\"name\"]==\"codex-rc\"]
shutil.copyfile(binary,out)
out.chmod(0o700)
"
          export RUST_RELEASE_TEST_BIN=/r/codex-rc-release-test
          if [[ "$t" == release-journal ]]; then
            /work/synthetic.sh
          elif [[ "$t" == release-chain ]]; then
            python -B -m unittest test_rust_release_chain
          elif [[ "$t" == personal-import ]]; then
            python -B ../scripts/test_rust_import_personal.py --rust-tests "$RUST_RELEASE_TEST_BIN"
          else
            python -B -m unittest test_rust_release_verify test_rust_release_download
          fi
          ;;
        *) cargo test --locked "$t" ;;
      esac
    done' bash "$@"
  exit
fi
if [[ $1 == push ]]; then
  # This extra fixture needs its own CA and fixed provider names in /etc/hosts.
  [[ $# == 1 ]] || exit 2
  PYTHONPATH=backend:tests:scripts .venv/bin/python -B scripts/test_rust_push_delivery.py "$binary" --dist "$dist"
  exit
fi
if [[ $1 == unit ]]; then
  # Only explicitly selected candidates can supply the embedded-asset test.
  if [[ $selected_binary == 1 ]]; then opts+=(-e RUST_CANDIDATE_BINARY=/work/candidate); fi
  # Offline cache and provenance tests read committed project inputs without
  # exposing the host checkout, its Git metadata or its mutable build cache.
  # scripts/build/release.py and the release notes use the scripts and docs mounts below.
  # The offline adapter checks the actual Devtool digest before the mocked run.
  inputs=(devtool configs/build requirements.lock requirements.txt requirements-dev.txt requirements-test.txt
    requirements-package-probe.txt rust/Cargo.toml rust/Cargo.lock frontend/package.json
    frontend/package-lock.json frontend/scripts .github/workflows/linux-release.yml examples/rust-rc.service)
  for file in "${inputs[@]}"; do
    opts+=(--mount "type=bind,src=$PWD/$file,dst=/work/src/$file,readonly")
  done
  # Only the SSH fixture fixes its AF_UNIX scratch path under /tmp. Keep normal
  # temporary files on /r and leave the container root read-only for other units.
  ssh_access=0
  if [[ ${2:-} == discover ]]; then
    if [[ ${3:-} == tests && ${4:-test_ssh_access.py} == test_ssh_access.py ]]; then ssh_access=1; fi
  else
    for name in "${@:2}"; do
      case ${name#tests.} in
        test_ssh_access|test_ssh_access.*) ssh_access=1; break ;;
      esac
    done
  fi
  if ((ssh_access)); then
    mkdir -m 700 "$private/ssh-tmp"
    opts+=(--mount "type=bind,src=$private/ssh-tmp,dst=/tmp")
  fi
fi
for d in backend scripts tests docs rust/src; do
  src=$PWD/$d
  if [[ -n $reference && ( $d == backend || $d == tests || $d == docs ) ]]; then
    src=$private/reference/$d
  fi
  opts+=(--mount "type=bind,src=$src,dst=/work/src/$d,readonly")
done
opts+=(--mount "type=bind,src=$PWD/examples/rust-rc.toml,dst=/work/src/examples/rust-rc.toml,readonly"
  --mount "type=bind,src=$PWD/examples/linux/codex-rc.service,dst=/work/src/examples/linux/codex-rc.service,readonly"
  --mount "type=bind,src=$PWD/LICENSE,dst=/work/src/LICENSE,readonly"
  -e PYTHONPATH=/work/src/backend:/work/src/scripts:/work/src/tests -e PYTHONUNBUFFERED=1
  --mount "type=bind,src=$(realpath "$binary"),dst=/work/candidate,readonly"
  --mount "type=bind,src=$PWD/.venv/lib/python3.13/site-packages,dst=/opt/python/lib/python3.13/site-packages,readonly")
docker run "${opts[@]}" "$id" bash -euc '
  mkdir -m 700 /r/home
  case "$1" in
    schema) python -B scripts/export-rust-schema.py --check ;;
    unit) shift; umask 077; python -B -m unittest "$@" ;;
    *) for name in "$@"; do
        [[ $name =~ ^[a-z0-9_]+$ ]] || exit 2
        python -B "scripts/test_rust_$name.py" /work/candidate --dist frontend/dist
       done ;;
  esac' bash "$@"
