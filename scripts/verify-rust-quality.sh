#!/usr/bin/env bash
# F24-103. Host-side companion to the Rust test mode. Never enter the builder recursively.
# Usage: bash scripts/verify-rust-quality.sh [full-HEAD-id]
# To keep logs, set RUST_QUALITY_OUT to a new directory outside the source tree.
# Optional RUST_QUALITY_AUDIT and RUST_QUALITY_AUDIT_SHA256 refer to an existing
# trusted receipt and its independently supplied digest. See rust_quality.py.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
scratch=$(realpath -e -- "${RUST_TMPDIR:-${TMPDIR:-/builder/RAN}}")
[[ $scratch != /tmp && $scratch != /tmp/* && $scratch != "$PWD" && $scratch != "$PWD"/* ]] ||
  { echo 'Provide a private scratch parent outside the checkout and /tmp.' >&2; exit 1; }
export RUST_TMPDIR="$scratch"
source scripts/rust_scratch.sh
[[ $(id -u) != 0 && $# -le 1 ]] || { echo 'Expected a non-root user and at most one commit.' >&2; exit 1; }

export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null GIT_OPTIONAL_LOCKS=0 GIT_NO_REPLACE_OBJECTS=1
export GIT_TERMINAL_PROMPT=0 GIT_NO_LAZY_FETCH=1 GIT_ALLOW_PROTOCOL=''
sha=$(git rev-parse --verify 'HEAD^{commit}')
[[ $sha =~ ^[a-f0-9]{40}$ && ${1-$sha} == "$sha" ]] ||
  { echo 'Rust tests and quality checks must use the same HEAD.' >&2; exit 1; }

work=$(mktemp -d "$TMPDIR/quality.XXXXXXXX")
trap 'rm -r -- "$work"' EXIT
# Full unittest discovery includes test_ssh_access, whose Unix sockets need a short path.
mkdir -m 700 "$work"/{home,input,run,run/result,ssh-tmp}
export HOME="$work/home" XDG_CACHE_HOME="$work/home/cache" TMPDIR="$work/run" TEMP="$work/run" TMP="$work/run"
image=$(docker image inspect --format '{{.Id}}' "${RUST_BUILDER_IMAGE:-codex-rc-rust-builder:1.101.0}")
deps=$(realpath -e .venv/lib/python3.13/site-packages)
ruff=$(realpath -e .venv/bin/ruff)
browsers=$(realpath -e "${PLAYWRIGHT_BROWSERS_PATH:-$PWD/.local/verify/browser}")

# The job sees only the selected archive, never the checkout, its Git config
# or remotes. Keep exactly the four objects needed by check-api-compat.py.
git archive --format=tar "$sha" > "$work/input/source.tar"
[[ $(git get-tar-commit-id < "$work/input/source.tar") == "$sha" ]]
base=$(tar -xOf "$work/input/source.tar" scripts/check-api-compat.py |
  sed -n 's/^BASELINE = "\([0-9a-f]\{40\}\)"$/\1/p')
[[ $base =~ ^[a-f0-9]{40}$ ]] || { echo 'Missing API compatibility baseline.' >&2; exit 1; }
git rev-parse "$base^{commit}" "$base^{tree}" "$base:docs" "$base:docs/api-v2.json" |
  git pack-objects --stdout > "$work/input/baseline.pack"
if [[ -n ${RUST_QUALITY_AUDIT:-} && -f $RUST_QUALITY_AUDIT && ! -L $RUST_QUALITY_AUDIT ]]; then
  if cp -- "$RUST_QUALITY_AUDIT" "$work/receipt"; then
    mv -- "$work/receipt" "$work/input/audit.json"
  else
    echo '::warning::Audit receipt unavailable. Continuing offline checks.' >&2
  fi
fi
printf 'root:x:0:0:root:/root:/bin/bash\nbuilder:x:%s:%s:builder:/work/home:/bin/bash\nnobody:x:65534:65534::/:/bin/false\n' \
  "$(id -u)" "$(id -g)" > "$work/input/passwd"

out=${RUST_QUALITY_OUT:-}
if [[ -n $out ]]; then
  out=$(realpath -m -- "$out")
  [[ $out != /tmp && $out != /tmp/* && $out != "$PWD" && $out != "$PWD"/* ]] ||
    { echo 'Provide a new report directory outside the checkout and /tmp.' >&2; exit 1; }
  mkdir -m 700 -- "$out"
  printf 'Rust quality %s, private reports %s\n' "$sha" "$out"
else
  out="$work/result"
  mkdir "$out"
  printf 'Rust quality %s, temporary reports only\n' "$sha"
fi
status=0
docker run --rm --pull never --network none --read-only --platform linux/amd64 \
  --user "$(id -u):$(id -g)" --cap-drop=ALL --security-opt=no-new-privileges --shm-size=1g \
  --mount "type=bind,src=$work/input,dst=/input,readonly" \
  --mount "type=bind,src=$work/input/passwd,dst=/etc/passwd,readonly" \
  --mount "type=bind,src=$work/ssh-tmp,dst=/tmp" \
  --mount "type=bind,src=$work/run,dst=/work" \
  --mount "type=bind,src=$out,dst=/work/result" \
  --mount "type=bind,src=$deps,dst=/deps,readonly" \
  --mount "type=bind,src=$ruff,dst=/usr/local/bin/ruff,readonly" \
  --mount "type=bind,src=$browsers,dst=/browsers,readonly" \
  -w /work -e HOME=/work/home -e TMPDIR=/work/t -e TMP=/work/t -e TEMP=/work/t \
  -e XDG_CACHE_HOME=/work/cache -e RUFF_CACHE_DIR=/work/cache/ruff -e PIP_CACHE_DIR=/work/cache/pip \
  -e PIP_NO_INDEX=1 -e PIP_DISABLE_PIP_VERSION_CHECK=1 -e PYTHONDONTWRITEBYTECODE=1 \
  -e PYTHONPATH=/work/src/backend:/deps -e PLAYWRIGHT_BROWSERS_PATH=/browsers -e PLAYWRIGHT_BROWSER=chromium \
  -e npm_config_cache=/work/npm -e npm_config_offline=true -e npm_config_audit=false -e npm_config_fund=false \
  -e npm_config_update_notifier=false -e CARGO_HOME=/work/cargo -e CARGO_NET_OFFLINE=true \
  -e GIT_CONFIG_NOSYSTEM=1 -e GIT_CONFIG_GLOBAL=/dev/null -e GIT_ALLOW_PROTOCOL=file \
  -e RUST_QUALITY_AUDIT_SHA256="${RUST_QUALITY_AUDIT_SHA256:-}" "$image" bash -euc '
    umask 077
    mkdir home t cache src
    tar -xf /input/source.tar -C src
    git init -q --bare api.git
    git --git-dir=/work/api.git index-pack --stdin < /input/baseline.pack >/dev/null
    git --git-dir=/work/api.git cat-file -e "$2:docs/api-v2.json"
    cp -r /opt/rc-npm npm
    cd src
    exec python -Bu scripts/rust_quality.py "$1"
  ' quality "$sha" "$base" || status=$?

[[ -s $out/quality.json && ! -L $out/quality.json ]] ||
  { echo "::error::Missing quality report (container exit $status)" >&2; exit 1; }

# Match the main CI failure locations and filenames. Never replace another job's log.
if [[ -n ${GITHUB_OUTPUT:-} ]]; then
  for suite in operations workspace-domains browser; do
    [[ -f "$out/$suite.failed" ]] || continue
    file="$suite.tap"
    if [[ $suite == browser ]]; then file=browser.log; fi
    runner=$(realpath -e "$RUNNER_TEMP")
    output=$(realpath -e "$GITHUB_OUTPUT")
    [[ $output != /tmp && $output != /tmp/* && $output != "$PWD"/* && -f $output ]]
    [[ $runner != "$PWD" && $runner != "$PWD"/* ]]
    [[ $runner != /tmp && $runner != /tmp/* && -f $out/$file && ! -L $out/$file ]]
    (set -C; cat -- "$out/$file" > "$runner/$file")
    printf 'failed=%s\n' "$suite" >> "$output"
    break
  done
fi
exit "$status"
