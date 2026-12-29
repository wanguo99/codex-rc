#!/usr/bin/env bash
# Reuse the pinned Linux image. Only dependency downloads have network access.
set -euo pipefail
source "$(dirname "$0")/rust_scratch.sh"
umask 077
cd "$(dirname "$0")/.."
(( $# <= 1 )) || { echo 'Expected one build mode.' >&2; exit 2; }
mode=${1-build}
case "$mode" in
  image) exec bash scripts/rust-builder-image.sh ;;
  prepare|test|dev|build|package|update) ;;
  *) echo "usage: $0 [prepare|image|test|dev|build|package|update]" >&2; exit 2 ;;
esac
[[ $(id -u) != 0 ]] || { echo 'Run as an ordinary user.' >&2; exit 1; }
sha=$(git rev-parse --verify HEAD)
if [[ $mode != prepare ]]; then
  git diff --quiet "$sha" -- && git diff --cached --quiet "$sha" -- ||
    { echo 'Commit tracked changes before building.' >&2; exit 1; }
fi
# Stop immediately on any verified audit failure. Incomplete receipts leave a
# distinct exit code even if every independent offline test subsequently passes.
quality=0
if [[ $mode == test ]]; then
  bash scripts/verify-rust-quality.sh "$sha" || quality=$?
  if [[ $quality != 0 && $quality != 2 ]]; then exit "$quality"; fi
  [[ $(git rev-parse --verify HEAD) == "$sha" ]] || { echo 'Test source changed.' >&2; exit 1; }
fi
base=""
web_receipt=""
history=${PREVIOUS_EVIDENCE_SHA256:-}
if [[ -n $history ]]; then
  [[ $mode == update && $history =~ ^[0-9a-f]{64}$ ]] || {
    echo 'Use a trusted preceding build evidence SHA-256 for update only.' >&2
    exit 2
  }
fi
web_only=0
if [[ ${RUST_WEB_REF+x} || ${PORTABLE_BASELINE+x} || ${RUST_WEB_EVENT+x} ]]; then
  [[ $mode == package && -z ${PREVIOUS_EXE:-} ]] || {
    echo 'A Web source predecessor is only valid for a standalone package.' >&2
    exit 2
  }
  web_only=1
fi
suffix=rust
if [[ $mode == package || $mode == update ]]; then suffix=rust-$mode; fi
out=${OUT:-$PWD/.local/artifacts/$sha/$suffix}
if [[ $mode == build || $mode == package || $mode == update ]]; then
  [[ ! -e "$out" && ! -L "$out" ]] || { echo 'Output already exists.' >&2; exit 1; }
fi
tag=${RUST_BUILDER_IMAGE:-codex-rc-rust-builder:1.101.0}
bundled=0
if [[ $mode != prepare ]] && image=$(docker image inspect --format '{{.Id}}' "$tag" 2>/dev/null); then
  bundled=1
elif [[ $mode == dev || ( $mode != prepare && -n ${RUST_BUILDER_IMAGE:-} ) ]]; then
  echo "Missing $tag. Load it or run prepare and image." >&2
  exit 1
else
  image=$(docker image inspect --format '{{.Id}}' codex-rc-builder:local)
fi
cache="$PWD/.local/rust-builder"
work=$(mktemp -d)
trap 'rm -r -- "$work"' EXIT
mkdir -p "$work/t" "$work/home" "$work/src" "$work/out"
if [[ $bundled == 0 ]]; then mkdir -p "$cache"; fi
if [[ $mode == prepare ]]; then
  # Warm only dependency caches, including when editing lockfiles locally.
  mkdir -p "$work/src/frontend" "$work/src/rust/src"
  cp frontend/package{,-lock}.json "$work/src/frontend/"
  cp rust/Cargo.{toml,lock} "$work/src/rust/"
  touch "$work/src/rust/src/main.rs"
else
  git archive "$sha" | tar -x -C "$work/src"
  if [[ $mode == dev ]]; then mkdir -p "$PWD/rust/target"; fi
  if [[ $web_only == 1 ]]; then
    ref=${RUST_WEB_REF:-}
    fallback=${CODEX_RC_PREVIOUS_COMMIT:-}
    if [[ -z $ref ]]; then fallback=${PORTABLE_BASELINE:-}; fi
    event=()
    origin=()
    if [[ ${RUST_WEB_EVENT+x} ]]; then
      event=(--event "$RUST_WEB_EVENT")
      origin=("$RUST_WEB_EVENT")
    fi
    base=$(python3 -IB "$work/src/scripts/rust_previous_commit.py" \
      --commit "$sha" --ref "$ref" --baseline "$fallback" "${event[@]}")
    TMPDIR="$work" RUST_TMPDIR="$work" bash "$work/src/scripts/rust_web_baseline.sh" \
      "$sha" "$ref" "$fallback" "$base" "$work/previous" "${origin[@]}"
    web_receipt=$(sha256sum "$work/previous/baseline-source.json" | cut -d " " -f 1)
  elif [[ $mode == update ]]; then
    inherited=()
    if [[ -n $history ]]; then inherited+=(--history-sha256 "$history"); fi
    python3 -IB "$work/src/scripts/rust_build_source.py" stage "${PREVIOUS_EXE:?Provide the previous candidate}" "$work/previous" "$sha" "${inherited[@]}"
    docker run --rm --read-only --network none --pull never --user "$(id -u):$(id -g)" \
      --security-opt=no-new-privileges --cap-drop=ALL \
      --mount "type=bind,src=$work/previous/codex-rc,dst=/previous,readonly" \
      "$image" /previous --package-info > "$work/observed.json"
    cmp "$work/previous/package-info.json" "$work/observed.json"
    if [[ -n $history ]]; then
      # A separate mount contains only this job's public export. Never pass
      # it through a checked-out web tree or expose the build job to it.
      mkdir -m700 "$work/export"
      docker run --rm --read-only --network none --pull never --user "$(id -u):$(id -g)" \
        --security-opt=no-new-privileges --cap-drop=ALL -e HOME=/r -e TMPDIR=/r -e TEMP=/r -e TMP=/r \
        --mount "type=bind,src=$work/previous/codex-rc,dst=/previous,readonly" \
        --mount "type=bind,src=$work/export,dst=/r" "$image" /previous --export-public-assets /r/files
      mv -T "$work/export/files" "$work/exported"
    fi
    base=$(python3 -IB -c 'import json,sys;print(json.load(open(sys.argv[1]))["rustCommit"])' "$work/observed.json")
    git archive "$base" frontend | tar -xf - -C "$work/previous"
  fi
fi
printf 'root:x:0:0:root:/root:/bin/bash\nbuilder:x:%s:%s:builder:/work/home:/bin/bash\nnobody:x:65534:65534::/:/usr/sbin/nologin\n' "$(id -u)" "$(id -g)" > "$work/passwd"
opts=(--rm --pull never --read-only -e CARGO_HOME=/work/t/cargo -e TMPDIR=/work/t -e TEMP=/work/t -e TMP=/work/t
  --platform linux/amd64 --user "$(id -u):$(id -g)" --cap-drop=ALL --security-opt=no-new-privileges
  --mount "type=bind,src=$work,dst=/work" --mount "type=bind,src=$work/passwd,dst=/etc/passwd,readonly"
  --workdir /work/src -e HOME=/work/home -e CARGO_BUILD_JOBS=8 -e CARGO_NET_RETRY=5 -e CARGO_HTTP_MULTIPLEXING=false)
if [[ $bundled == 0 ]]; then
  opts+=(--mount "type=bind,src=$cache,dst=/cache" -e CARGO_HOME=/cache/cargo
    -e RUSTUP_HOME=/cache/rustup -e RUSTUP_TOOLCHAIN=1.101.0 -e npm_config_cache=/cache/npm)
fi
if [[ $mode == dev ]]; then
  opts+=(--mount "type=bind,src=$PWD/rust/target,dst=/work/src/rust/target")
fi
if [[ $mode == prepare ]]; then
  docker run "${opts[@]}" "$image" bash -ec '
    set -euo pipefail
    export PATH="/cache/cargo/bin:$PATH"
    if [[ ! -x /cache/cargo/bin/rustup ]]; then
      curl --proto "=https" --fail --location --retry 3 \
        https://static.rust-lang.org/rustup/archive/1.29.4/x86_64-unknown-linux-gnu/rustup-init \
        -o /work/rustup-init
      echo "dd881cd289f588cae10e098b675fe77e2dc66cba7246a2ef2381f33a0f363c13  /work/rustup-init" | sha256sum -c -
      chmod 700 /work/rustup-init
      /work/rustup-init -y --no-modify-path --default-toolchain none
    fi
    toolchain="/cache/rustup/toolchains/$RUSTUP_TOOLCHAIN-x86_64-unknown-linux-gnu"
    if [[ ! -x $toolchain/bin/rustc || ! -x $toolchain/bin/rustfmt || ! -x $toolchain/bin/cargo-clippy ]]; then
      rustup toolchain install "$RUSTUP_TOOLCHAIN" --profile minimal --component rustfmt --component clippy --no-self-update
    fi
    rustc --version
    cargo fetch --manifest-path rust/Cargo.toml --locked
    npm --prefix frontend ci --ignore-scripts --no-audit --no-fund
  '
  exit 0
fi
echo "Building $sha with $image"
docker run "${opts[@]}" --network none -e CARGO_NET_OFFLINE=true -e npm_config_offline=true \
  -e PREVIOUS_EVIDENCE_SHA256="$history" -e MODE="$mode" -e PREVIOUS_COMMIT="$base" -e WEB_SOURCE_SHA256="$web_receipt" -e BUNDLED="$bundled" -e CODEX_RC_RUST_COMMIT="$sha" \
  -e CODEX_RC_WEB_COMMIT="$sha" -e CODEX_RC_BUILD_PROFILE="$mode" "$image" bash -ec '
  set -euo pipefail
  if [[ $BUNDLED == 1 ]]; then
    sha256sum -c /opt/rc-locks
    export npm_config_cache=/work/t/npm
    cp -r /opt/rc-npm "$npm_config_cache"
  else
    export PATH="/cache/cargo/bin:$PATH"
  fi
  rustc --version
  npm --prefix frontend ci --no-audit --no-fund --offline
  npm --prefix frontend run build
  node scripts/rust_candidate_assets.mjs frontend > /work/t/asset-budgets.json
  review=()
  if [[ $MODE == update || -n $WEB_SOURCE_SHA256 ]]; then
    prior=/work/previous/frontend
    retain=(--previous-commit "$PREVIOUS_COMMIT" --commit "$CODEX_RC_RUST_COMMIT")
    if [[ -n $WEB_SOURCE_SHA256 ]]; then
      retain+=(--web-receipt "$WEB_SOURCE_SHA256")
      npm --prefix "$prior" ci --offline --ignore-scripts --no-audit --no-fund
      VITE_CODEX_RC_BUILD="$PREVIOUS_COMMIT" npm --prefix "$prior" run build
    else
      npm --prefix "$prior" ci --no-audit --no-fund --offline
      npm --prefix "$prior" run build
    fi
    if [[ -n $PREVIOUS_EVIDENCE_SHA256 ]]; then
      retain+=(--history-sha256 "$PREVIOUS_EVIDENCE_SHA256")
      review+=(--history-sha256 "$PREVIOUS_EVIDENCE_SHA256")
    fi
    python -IB scripts/rust_retain_assets.py "${retain[@]}"
    python -IB scripts/rust_retain_assets.py "${retain[@]}" --verify
    review+=(--previous-frontend /work/previous/frontend --previous-commit "$PREVIOUS_COMMIT")
  fi
  cd rust
  cargo fmt --check
  cargo clippy --frozen --all-targets -- -D warnings
  cargo test --frozen
  if [[ $MODE == test ]]; then exit 0; fi
  if [[ $MODE == dev ]]; then
    cargo build --frozen
    exit 0
  fi
  cargo build --release --frozen --message-format=json-render-diagnostics > /work/t/cargo.jsonl
  install -m 755 target/release/codex-rc /work/out/codex-rc
  /work/out/codex-rc --package-info > /work/out/package-info.json
  cd /work/src
  binary_sha256=$(sha256sum /work/out/codex-rc | cut -d " " -f 1)
  python -B scripts/rust_candidate_inventory.py /work/out/codex-rc /work/out \
    --commit "$CODEX_RC_RUST_COMMIT" --sha256 "$binary_sha256" --cargo-messages /work/t/cargo.jsonl "${review[@]}"
  python -IB scripts/rust_build_source.py attest /work/out
  cd /work/out
  files=(codex-rc package-info.json build-evidence.json component-inventory.json notice-review.json)
  sha256sum "${files[@]}" > SHA256SUMS
  sha256sum -c SHA256SUMS
  cd /work/src
  python -IB scripts/test_rust_release_probe.py /work/out/codex-rc --dist frontend/dist --commit "$CODEX_RC_RUST_COMMIT"
  if [[ $MODE == package || $MODE == update ]]; then
    archive=(/work/out --commit "$CODEX_RC_RUST_COMMIT" --dist frontend/dist)
    python -IB scripts/rust_linux_candidate.py "${archive[@]}"
    python -IB scripts/rust_linux_candidate.py "${archive[@]}" --verify
  fi
'
if [[ $mode == test ]]; then exit "$quality"; fi
if [[ $mode == dev ]]; then echo "Output: rust/target/debug/codex-rc"; exit 0; fi
mkdir -p "$(dirname "$out")"
mv -T --no-clobber -- "$work/out" "$out"
[[ ! -e "$work/out" ]] || { echo "Output destination changed." >&2; exit 1; }
printf 'Output: %s\n' "$out"
