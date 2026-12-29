#!/usr/bin/env bash
# Reuse the pinned Linux image. Only dependency downloads have network access.
set -euo pipefail
source "$(dirname "$0")/rust_scratch.sh"
umask 077
cd "$(dirname "$0")/.."
mode=${1:-build}
case "$mode" in
  image) exec bash scripts/rust-builder-image.sh ;;
  prepare|dev|build) ;;
  *) echo "usage: $0 [prepare|image|dev|build]" >&2; exit 2 ;;
esac
[[ $(id -u) != 0 ]] || { echo 'Run as an ordinary user.' >&2; exit 1; }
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
sha=$(git rev-parse HEAD)
cache="$PWD/.local/rust-builder"
out=${OUT:-$PWD/.local/artifacts/$sha/rust}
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
elif [[ $mode == dev ]]; then
  # Include current Rust edits without exposing Git credentials or user files.
  git archive "$sha" frontend | tar -x -C "$work/src"
  mkdir -p "$work/src/rust" "$PWD/rust/target"
  cp -r rust/Cargo.{toml,lock} rust/src "$work/src/rust/"
else
  git diff --quiet HEAD -- || { echo 'Commit changes before packaging.' >&2; exit 1; }
  [[ ! -e "$out" ]] || { echo "Output already exists: $out" >&2; exit 1; }
  git archive "$sha" | tar -x -C "$work/src"
fi
printf 'root:x:0:0:root:/root:/bin/bash\nbuilder:x:%s:%s:builder:/work/home:/bin/bash\n' "$(id -u)" "$(id -g)" > "$work/passwd"
opts=(--rm --read-only -e CARGO_HOME=/work/t/cargo -e TMPDIR=/work/t -e TEMP=/work/t -e TMP=/work/t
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
  -e MODE="$mode" -e BUNDLED="$bundled" -e CODEX_RC_RUST_COMMIT="$sha" \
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
  cd rust
  cargo fmt --check
  cargo clippy --frozen --all-targets -- -D warnings
  cargo test --frozen
  if [[ $MODE == dev ]]; then
    cargo build --frozen
    exit 0
  fi
  cargo build --release --frozen
  install -m 755 target/release/codex-rc /work/out/codex-rc
  /work/out/codex-rc --package-info > /work/out/package-info.json
  cd /work/out
  python - << "PY"
import hashlib, json, os, pathlib

def digest(name):
    with open(name, "rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()

info = json.loads(pathlib.Path("package-info.json").read_text(encoding="utf-8"))
commit, profile = os.environ["CODEX_RC_RUST_COMMIT"], os.environ["CODEX_RC_BUILD_PROFILE"]
if info.get("rustCommit") != commit or info.get("webCommit") != commit or info.get("buildProfile") != profile:
    raise SystemExit("Packaged executable does not identify the selected source")
evidence = dict(sourceCommit=commit, binarySha256=digest("codex-rc"),
                packageInfoSha256=digest("package-info.json"), profile=profile)
pathlib.Path("build-evidence.json").write_text(json.dumps(evidence, separators=(",", ":")) + "\n", encoding="utf-8")
PY
  sha256sum codex-rc package-info.json build-evidence.json > SHA256SUMS
'
if [[ $mode == dev ]]; then echo "Output: rust/target/debug/codex-rc"; exit 0; fi
mkdir -p "$(dirname "$out")"
mv -T "$work/out" "$out"
printf 'Output: %s\n' "$out"
