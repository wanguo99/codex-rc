#!/usr/bin/env bash
# Only the two-client mode runs a synthetic turn. No host Codex profile or network.
set -euo pipefail
source "$(dirname "$0")/rust_scratch.sh"
cd "$(dirname "$0")/.."
[[ $(id -u) != 0 ]] || { echo 'Run as an ordinary user.' >&2; exit 1; }
rc=$(realpath -e "${1:-rust/target/debug/codex-rc}")
cli=$(realpath -e "${CODEX_BIN:-$(command -v codex)}")
if [[ $cli == */bin/codex.js ]]; then
  cli=$(realpath -e "$(dirname "$cli")/../node_modules/@openai/codex-linux-x64/vendor/x86_64-unknown-linux-musl/bin/codex")
fi
[[ -x $cli && -x $rc ]] || { echo 'Set CODEX_BIN to the native Linux x64 executable.' >&2; exit 1; }
deps=$(realpath -e .venv/lib/python3.13/site-packages)
image=$(docker image inspect --format '{{.Id}}' codex-rc-builder:local)
files=()
for module in test_rust_native_clients rust_native rust_fixture rust_cli rust_contract; do
  files+=(-v "$PWD/scripts/$module.py:/scripts/$module.py:ro")
done
scratch=$(mktemp -d)
trap 'rm -r -- "$scratch"' EXIT
driver=test_rust_native_clients.py
if [[ ${2:-} == --readonly ]]; then
  driver=test_rust_native_readonly.py
  for script in "$driver" verify-isolated-ssh.py; do
    files+=(-v "$PWD/scripts/$script:/scripts/$script:ro")
  done
fi
case ${2:-} in
  ""|--readonly)
    # The CLI uses a fixed Linux path regardless of TMPDIR. Mount only this
    # user's ephemeral socket directory. Never bind the host runtime path.
    mkdir -m 700 "$scratch/control"
    listener=(--mount "type=bind,src=$scratch/control,dst=/tmp/codex-daemon-$(id -u)") ;;
  --loopback) listener=(-e RC_FIXTURE_WS=1) ;;
  *) echo "Expected BINARY [--loopback|--readonly]." >&2; exit 2 ;;
esac
docker run --rm --pull never --network none "${listener[@]}" --security-opt=no-new-privileges --cap-drop=ALL --read-only \
  --user "$(id -u):$(id -g)" --mount "type=bind,src=$scratch,dst=/r" \
  "${files[@]}" -v "$PWD/backend/codex_rc:/backend/codex_rc:ro" -v "$deps:/deps:ro" \
  -v "$cli:/usr/local/bin/codex:ro" -v "$rc:/usr/local/bin/codex-rc:ro" \
  -e TMPDIR=/r -e TEMP=/r -e TMP=/r -e HOME=/r -e USER=fixture -e LOGNAME=fixture -e PYTHONPATH=/scripts:/backend:/deps -w /r "$image" \
  python -u -B "/scripts/$driver"
