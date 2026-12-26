#!/usr/bin/env bash
# Reuse the pinned Linux image. Only dependency downloads have network access.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
mode=${1:-build}
case "$mode" in prepare|build) ;; *) echo "usage: $0 [prepare|build]" >&2; exit 2 ;; esac
[[ $(id -u) != 0 ]] || { echo 'Run as an ordinary user.' >&2; exit 1; }
image=$(docker image inspect --format '{{.Id}}' codex-rc-builder:local)
sha=$(git rev-parse HEAD)
cache="$PWD/.local/rust-builder"
out=${OUT:-$PWD/.local/artifacts/$sha/rust}
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
mkdir -p "$cache" "$work/home" "$work/src" "$work/out"
if [[ $mode == prepare ]]; then
  # Warm only dependency caches, including when editing lockfiles locally.
  mkdir -p "$work/src/frontend" "$work/src/rust/src"
  cp frontend/package{,-lock}.json "$work/src/frontend/"
  cp rust/Cargo.{toml,lock} "$work/src/rust/"
  touch "$work/src/rust/src/main.rs"
else
  git diff --quiet HEAD -- || { echo 'Commit changes before packaging.' >&2; exit 1; }
  [[ ! -e "$out" ]] || { echo "Output already exists: $out" >&2; exit 1; }
  git archive "$sha" | tar -x -C "$work/src"
fi
printf 'root:x:0:0:root:/root:/bin/bash\nbuilder:x:%s:%s:builder:/work/home:/bin/bash\n' "$(id -u)" "$(id -g)" > "$work/passwd"
opts=(--rm --platform linux/amd64 --user "$(id -u):$(id -g)" --cap-drop=ALL --security-opt=no-new-privileges
  --mount "type=bind,src=$work,dst=/work" --mount "type=bind,src=$work/passwd,dst=/etc/passwd,readonly"
  --mount "type=bind,src=$cache,dst=/cache" --workdir /work/src
  -e HOME=/work/home -e CARGO_HOME=/cache/cargo -e RUSTUP_HOME=/cache/rustup -e RUSTUP_TOOLCHAIN=1.101.0
  -e CARGO_BUILD_JOBS=8 -e CARGO_NET_RETRY=5 -e CARGO_HTTP_MULTIPLEXING=false -e npm_config_cache=/cache/npm)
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
    cargo fetch --manifest-path rust/Cargo.toml --locked --target x86_64-unknown-linux-gnu
    npm --prefix frontend ci --ignore-scripts --no-audit --no-fund
  '
  exit 0
fi
echo "Building $sha with $image"
docker run "${opts[@]}" --network none -e CARGO_NET_OFFLINE=true -e npm_config_offline=true "$image" bash -ec '
  set -euo pipefail
  export PATH="/cache/cargo/bin:$PATH"
  rustc --version
  npm --prefix frontend ci --no-audit --no-fund --offline
  npm --prefix frontend run build
  cd rust
  cargo fmt --check
  cargo clippy --frozen --all-targets -- -D warnings
  cargo test --frozen
  cargo build --release --frozen
  install -m 755 target/release/codex-rc /work/out/codex-rc
  /work/out/codex-rc --package-info
  cd /work/out
  sha256sum codex-rc > SHA256SUMS
'
mkdir -p "$(dirname "$out")"
mv -T "$work/out" "$out"
printf 'Output: %s\n' "$out"
