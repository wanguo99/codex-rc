#!/usr/bin/env bash
# Only this temporary container runs a turn. No host Codex profile or network.
set -euo pipefail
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
docker run --rm --network none --security-opt=no-new-privileges --cap-drop=ALL --read-only \
  --user "$(id -u):$(id -g)" --tmpfs /tmp:size=400m,mode=1777 \
  "${files[@]}" -v "$PWD/backend/codex_rc:/backend/codex_rc:ro" -v "$deps:/deps:ro" \
  -v "$cli:/usr/local/bin/codex:ro" -v "$rc:/usr/local/bin/codex-rc:ro" \
  -e HOME=/tmp -e PYTHONPATH=/scripts:/backend:/deps -w /tmp "$image" \
  python -u -B /scripts/test_rust_native_clients.py
