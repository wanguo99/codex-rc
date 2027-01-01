#!/usr/bin/env bash
# Two disposable Linux jobs. Only a synthetic packet crosses the mount boundary.
set -euo pipefail
source "$(dirname "$0")/rust_scratch.sh"
cd "$(dirname "$0")/.."
umask 077
[[ $(id -u) != 0 && $# == 2 && $2 =~ ^[0-9a-f]{40}$ ]] || {
  echo 'Usage: bash scripts/verify-rust-transfer.sh BINARY FULL_COMMIT' >&2
  exit 2
}
[[ -f $1 && -x $1 && ! -L $1 ]]
binary=$(realpath -e "$1")
commit=$2
image=$(docker image inspect --format '{{.Id}}' codex-rc-rust-builder:1.101.0)
private=$(mktemp -d)
trap 'rm -r -- "$private"' EXIT
mkdir -m700 "$private"/{source,destination,packet}
digest=$(sha256sum "$binary" | cut -d " " -f 1)
opts=(--rm --network none --pull never --read-only --cap-drop=ALL --security-opt=no-new-privileges
  --user "$(id -u):$(id -g)" -e HOME=/r -e TMPDIR=/r -e TMP=/r -e TEMP=/r -e SQLITE_TMPDIR=/r
  -e PYTHONPATH=/work/backend:/work/scripts:/deps -w /r
  --mount "type=bind,src=$PWD/backend,dst=/work/backend,readonly"
  --mount "type=bind,src=$PWD/scripts,dst=/work/scripts,readonly"
  --mount "type=bind,src=$PWD/.venv/lib/python3.13/site-packages,dst=/deps,readonly"
  --mount "type=bind,src=$binary,dst=/candidate,readonly")
run_transfer_stage() {
  local stage=$1 mode=
  shift
  if [[ $stage == destination ]]; then mode=,readonly; fi
  docker run "${opts[@]}" --mount "type=bind,src=$private/$stage,dst=/r" \
    --mount "type=bind,src=$private/packet,dst=/in$mode" \
    "$image" python -B /work/scripts/rust_transfer.py "$stage" /in/synthetic.json \
    --binary /candidate --commit "$commit" "$@"
}
run_transfer_stage source > "$private/sent"
proof=$(python3 -IB -c 'import json,sys; print(json.load(sys.stdin)["sha256"])' < "$private/sent")
[[ $proof =~ ^[0-9a-f]{64}$ ]]
[[ $(sha256sum "$private/packet/synthetic.json" | cut -d " " -f 1) == "$proof" ]]
run_transfer_stage destination --sha256 "$proof" --allow-same-host > "$private/received"
[[ $(sha256sum "$binary" | cut -d " " -f 1) == "$digest" ]]
[[ $(sha256sum "$private/packet/synthetic.json" | cut -d " " -f 1) == "$proof" ]]
python3 -IB - "$private" "$digest" "$commit" <<'PY'
import json
from pathlib import Path
import sys

root, digest, commit = Path(sys.argv[1]), *sys.argv[2:]
sent, result = (json.loads((root / name).read_bytes()) for name in ("sent", "received"))
for field in ("source", "sourceBinary", "schema", "snapshotTimesNs", "verifiedSnapshot", "sha256"):
    if result[field] != sent[field]:
        raise SystemExit("Source handoff evidence changed")
if not (
    result["sameHost"] is True and result["source"] == result["destination"] == "Linux"
    and result["sourceBinary"] == result["destinationBinary"]
    and result["sourceBinary"]["commit"] == commit and result["sourceBinary"]["sha256"] == digest
    and result["schema"] == 25 and result["personalSchema"] > 0
    and {"vault-rotation-resumed", "online-committed-snapshot"} <= set(sent["checks"])
    and {"source-required", "active-writer-excluded", "native-operation-not-replayed",
         "old-device-revoked", "fresh-device-revoked", "target-revoked",
         "operation-conflict-blocked", "revocation-times-preserved"} <= set(result["checks"])
    and not any(any((root / name).iterdir()) for name in ("source", "destination"))
):
    raise SystemExit("Incomplete isolated handoff")
print(json.dumps({"source": sent, "receipt": result}, sort_keys=True))
PY
