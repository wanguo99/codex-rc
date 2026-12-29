#!/usr/bin/env bash
# Only the selected compiler, verified dependency packages and lock digests
# may enter the Docker context. Never copy a checkout, HOME or registry config.
set -euo pipefail
source "$(dirname "$0")/rust_scratch.sh"
umask 077
cd "$(dirname "$0")/.."
cache="$PWD/.local/rust-builder"
toolchain=1.101.0-x86_64-unknown-linux-gnu
tag=${RUST_BUILDER_IMAGE:-codex-rc-rust-builder:1.101.0}
base=$(docker image inspect --format '{{.Id}}' codex-rc-builder:local)
[[ $(id -u) != 0 ]] || { echo 'Run as an ordinary user.' >&2; exit 1; }
[[ -x "$cache/rustup/toolchains/$toolchain/bin/rustc" ]] || {
  echo 'Run bash scripts/container-build-rust.sh prepare first.' >&2
  exit 1
}
work=$(mktemp -d)
trap 'rm -r -- "$work"' EXIT
ctx="$work/context"
mkdir -p "$work/t" "$ctx/npm" "$work/rust/src" "$work/frontend"
cp rust/builder/Dockerfile "$ctx/"
cp rust/Cargo.{toml,lock} "$work/rust/"
cp frontend/package{,-lock}.json "$work/frontend/"
touch "$work/rust/src/main.rs"
sha256sum rust/Cargo.{toml,lock} frontend/package{,-lock}.json > "$ctx/SHA256SUMS"
locks=$(sha256sum "$ctx/SHA256SUMS" | cut -d' ' -f1)
opts=(--rm --platform linux/amd64 --network none --user "$(id -u):$(id -g)"
  --cap-drop=ALL --security-opt=no-new-privileges --mount "type=bind,src=$work,dst=/work" -e HOME=/work/t
  -e TMPDIR=/work/t -e TMP=/work/t -e TEMP=/work/t -e CARGO_HOME=/work/t/cargo -e npm_config_cache=/work/t/npm)
docker run "${opts[@]}" --mount "type=bind,src=$cache,dst=/cache" -e CARGO_HOME=/cache/cargo \
  -e PATH="/cache/rustup/toolchains/$toolchain/bin:/opt/python/bin:/usr/local/bin:/usr/bin:/bin" \
  "$base" bash -euc '
    cargo vendor --manifest-path rust/Cargo.toml --versioned-dirs --frozen -q context/vendor
    python - << "PY"
import base64, hashlib, json, pathlib
for pkg in json.load(open("frontend/package-lock.json"))["packages"].values():
    if not pkg.get("resolved", "").startswith("https://registry.npmjs.org/"):
        continue
    algorithm, encoded = pkg["integrity"].split("-", 1)
    if algorithm != "sha512":
        raise ValueError("Unsupported npm integrity type")
    digest = base64.b64decode(encoded, validate=True).hex()
    key = pathlib.Path(algorithm, digest[:2], digest[2:4], digest[4:])
    source = pathlib.Path("/cache/npm/_cacache/content-v2") / key
    if not source.is_file():
        continue  # Optional packages for other platforms
    body = source.read_bytes()
    if hashlib.sha512(body).hexdigest() != digest:
        raise ValueError("npm archive checksum mismatch")
    output = pathlib.Path("context/npm") / key
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(body)
PY
  '
cp -a "$cache/rustup/toolchains/$toolchain" "$ctx/toolchain"
cat > "$ctx/config.toml" <<'TOML'
[source.crates-io]
replace-with = "vendored-sources"

[source.vendored-sources]
directory = "/opt/rust-vendor"
TOML
chmod -R a+rX "$ctx"
# Promote only after both package managers resolve dependencies with
# an empty home and without the host cache or network.
docker build --network none --platform linux/amd64 --pull=false --iidfile "$work/id" \
  --build-arg "BASE_ID=$base" --build-arg "LOCK_ID=$locks" "$ctx"
id=$(cat "$work/id")
docker run "${opts[@]}" -w /work "$id" bash -euc '
  sha256sum -c /opt/rc-locks
  cargo metadata --manifest-path rust/Cargo.toml --format-version 1 --frozen >/dev/null
  cp -r /opt/rc-npm /work/t/npm
  npm --prefix frontend ci --offline --no-audit --no-fund
'
docker tag "$id" "$tag"
printf 'Ready: %s (%s)\n' "$tag" "$id"
