#!/usr/bin/env bash
# F24-161. Only read inputs from a verified local build and private signing job.
set -euo pipefail
source "$(dirname "$0")/rust_scratch.sh"
cd "$(dirname "$0")/.."
umask 077
if [[ $(id -u) == 0 || ( $# != 6 && $# != 7 ) || ! $6 =~ ^[0-9a-f]{40}$ ]]; then
  echo "Usage: bash $0 OLD_PROGRAM OLD_CLEAN_DIST CANDIDATE SIGNED TEST_PUBLIC_KEY NEXT_COMMIT [NEXT_CLEAN_DIST]" >&2
  exit 2
fi
[[ ${1##*/} == codex-rc && -f $1 && -x $1 && ! -L $1 && -f $2/index.html && -d $3 && -d $4 && -f $5 ]]
prior=$(dirname "$(realpath -e "$1")")
image=$(docker image inspect --format '{{.Id}}' codex-rc-rust-builder:1.101.0)
private=$(mktemp -d)
trap 'rm -r -- "$private"' EXIT
inputs=()
readonly_file() {
  [[ -f $1 && ! -L $1 ]]
  inputs+=(--mount "type=bind,src=$(realpath -e "$1"),dst=$2,readonly")
}
for path in LICENSE examples/rust-rc.service examples/rust-rc.toml docs/rust-rc-linux.md \
  rust/Cargo.toml rust/Cargo.lock rust/src/schema.sql frontend/package.json frontend/package-lock.json; do
  readonly_file "$path" "/source/$path"
done
for item in codex-rc package-info.json build-evidence.json component-inventory.json notice-review.json; do
  readonly_file "$prior/$item" "/previous/$item"
done
readonly_file "$5" /public-key
if [[ $# == 7 ]]; then
  [[ -f $7/index.html && ! -L $7 ]]
  inputs+=(--mount "type=bind,src=$(realpath -e "$7"),dst=/next-dist,readonly")
fi
docker run --rm -i --network none --read-only --pull never --platform linux/amd64 \
  --user "$(id -u):$(id -g)" --cap-drop=ALL --security-opt=no-new-privileges \
  -e HOME=/r -e TMPDIR=/r -e TMP=/r -e TEMP=/r -e SQLITE_TMPDIR=/r -w /r \
  --mount "type=bind,src=$private,dst=/r" --mount "type=bind,src=$PWD/scripts,dst=/source/scripts,readonly" \
  --mount "type=bind,src=$PWD/.venv/lib/python3.13/site-packages,dst=/deps,readonly" \
  --mount "type=bind,src=$(realpath -e "$2"),dst=/dist,readonly" \
  --mount "type=bind,src=$(realpath -e "$3"),dst=/candidate,readonly" \
  --mount "type=bind,src=$(realpath -e "$4"),dst=/signed,readonly" \
  "${inputs[@]}" "$image" python -IB - "$6" "$#" <<'PY'
import json, os, sys
from pathlib import Path

os.umask(0o077)
sys.path[:0] = ["/source/scripts", "/deps"]
import rust_linux_candidate as linux
import rust_linux_gate as gate
import rust_publish_build as build
import rust_release_sign as signing
from test_rust_previous_service import exercise

linux.offline()
prior = Path("/previous/codex-rc")
candidate = Path("/candidate")
signed = Path("/signed")
pins = dict(previous=prior, public_key=Path("/public-key"), commit=sys.argv[1], version="0.0.4")
plan, files = signing.verified_bundle(signed, **pins)
manifest = build.measured(candidate, prior, pins["commit"], pins["version"])
linux.require(plan["manifest"] == manifest and files[signing.ARCHIVE] == linux.read(candidate / linux.ARCHIVE, signing.LIMIT),
              "Expected the exact measured archive")
evidence = linux.document(linux.read(candidate / signing.EVIDENCE))
linux.require(evidence["previousEvidenceSha256"] == linux.digest(prior.with_name(signing.EVIDENCE)),
              "Unexpected historical build evidence")
result = exercise(prior, Path("/dist"), manifest=signed / signing.MANIFEST,
                  inventory=candidate / signing.INVENTORY, evidence_sha256=evidence["previousEvidenceSha256"])
linux.require(result["probe"]["match"] == "build-marker", "Expected a genuinely stamped predecessor")
switch = gate.smoke(Path("/source"), candidate, prior, candidate, manifest)
linux.require(switch == build.expected_smoke(manifest), "Replacement or rollback not confirmed")
successor = None
if sys.argv[2] == "7":
    _, hashes, _ = signing.unpack(files[signing.ARCHIVE])
    successor = exercise(candidate / signing.BINARY, Path("/next-dist"), evidence_sha256=hashes[signing.EVIDENCE])
    linux.require(successor["probe"]["match"] == "build-marker"
                  and successor["binarySha256After"] == switch["upgrade"], "Unverified successor index")
linux.require(signing.verified_bundle(signed, **pins) == (plan, files)
              and build.measured(candidate, prior, pins["commit"], pins["version"]) == manifest,
              "Inputs changed during smoke")
print(json.dumps(dict(previous=result, switch=switch, successor=successor), sort_keys=True))
PY
