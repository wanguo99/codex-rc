#!/usr/bin/env bash
# Rebuild a historical release for private upgrade/rollback tests. Do not
# change the active tree, its Cargo files, or the installed program.
set -euo pipefail
source "$(dirname "$0")/rust_scratch.sh"
umask 077
cd "$(dirname "$0")/.."
[[ $(id -u) != 0 && $# == 2 && $1 =~ ^[0-9a-f]{40}$ && ! -e $2 ]] || {
  echo "usage: $0 COMMIT NEW_OUTPUT_DIRECTORY" >&2
  exit 2
}
previous=$1
git merge-base --is-ancestor "$previous" HEAD
git diff --quiet "$previous" HEAD -- frontend
image=$(docker image inspect --format '{{.Id}}' codex-rc-rust-builder:1.101.0)
[[ $image == sha256:9972c2f76f80ba852e2500af519e2095a92c3c384acb5606a237b852cc31fff4 ]]
work=$(mktemp -d)
trap 'rm -r -- "$work"' EXIT
mkdir -p "$work/src" "$work/home" "$work/t" "$work/out"
inputs=(frontend rust/src rust/Cargo.toml rust/Cargo.lock)
for file in examples/rust-rc.toml scripts/github-release.pub; do
  if git cat-file -e "$previous:$file" 2>/dev/null; then inputs+=("$file"); fi
done
git archive "$previous" "${inputs[@]}" | tar -xf - -C "$work/src"
for file in frontend/package.json frontend/package-lock.json rust/Cargo.toml rust/Cargo.lock; do
  hash=$(git show "$previous:$file" | sha256sum | cut -d' ' -f1)
  printf '%s  %s\n' "$hash" "$file" >> "$work/previous.sha256"
done
# Older manifests may select fewer features from the same vendored crates.
# Check them against their own commit and require frozen offline resolution.
docker run --rm --read-only -e CARGO_HOME=/work/t/cargo -e TMPDIR=/work/t -e TMP=/work/t -e TEMP=/work/t \
  --pull never --network none --user "$(id -u):$(id -g)" \
  --security-opt=no-new-privileges --cap-drop=ALL --mount "type=bind,src=$work,dst=/work" \
  --workdir /work/src -e CODEX_RC_RUST_COMMIT="$previous" -e CODEX_RC_WEB_COMMIT="$previous" \
  -e CODEX_RC_BUILD_PROFILE=build -e HOME=/work/home -e CARGO_NET_OFFLINE=true \
  -e CARGO_BUILD_JOBS=8 -e npm_config_offline=true -e npm_config_cache=/work/t/npm "$image" bash -euc '
    sha256sum -c /work/previous.sha256
    cp -r /opt/rc-npm /work/t/npm
    npm --prefix frontend ci --offline --no-audit --no-fund
    npm --prefix frontend run build
    cd rust
    cargo build --release --frozen
    install -m 755 target/release/codex-rc /work/out/codex-rc
    cd /work/out
    ./codex-rc --package-info > package-info.json
    sha256sum codex-rc package-info.json > SHA256SUMS
  '
mkdir -p "$(dirname "$2")"
mkdir -m 700 "$2"
cp -p "$work/out/"* "$2/"
(cd "$2" && sha256sum -c SHA256SUMS && cat package-info.json)
