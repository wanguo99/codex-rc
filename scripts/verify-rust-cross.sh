#!/usr/bin/env bash
# Cross-link only. No target image or hardware is run by this check.
set -euo pipefail
source "$(dirname "$0")/rust_scratch.sh"
umask 077
cd "$(dirname "$0")/.."
[[ $(id -u) != 0 && $# -le 1 ]] || exit 2
sha=${1:-$(git rev-parse HEAD)}
[[ $sha =~ ^[0-9a-f]{40}$ ]]
git merge-base --is-ancestor "$sha" HEAD
image=$(docker image inspect --format '{{.Id}}' codex-rc-rust-builder:1.101.0-cross)
work=$(mktemp -d)
trap 'rm -r -- "$work"' EXIT
cache=${RUST_CROSS_CACHE:-$work/cache}
mkdir -p "$cache" "$work/home" "$work/t" "$work/src"
cache=$(realpath -e "$cache")
git archive "$sha" frontend examples/rust-rc.toml scripts/github-release.pub rust/Cargo.toml rust/Cargo.lock rust/src | tar -xf - -C "$work/src"
printf 'Cross-check %s %s\n' "$sha" "$image"
docker run --rm --read-only -e CARGO_HOME=/work/t/cargo -e TMPDIR=/work/t -e TMP=/work/t -e TEMP=/work/t \
  --pull never --network none --user "$(id -u):$(id -g)" \
  --security-opt=no-new-privileges --cap-drop=ALL -e HOME=/work/home \
  --mount "type=bind,src=$work,dst=/work" --mount "type=bind,src=$cache,dst=/work/target" \
  -e ZIG_GLOBAL_CACHE_DIR=/work/t/global -e ZIG_LOCAL_CACHE_DIR=/work/t/local \
  --workdir /work/src -e CODEX_RC_RUST_COMMIT="$sha" -e CODEX_RC_WEB_COMMIT="$sha" \
  -e CODEX_RC_BUILD_PROFILE=cross -e CARGO_NET_OFFLINE=true -e CARGO_BUILD_JOBS=8 \
  -e npm_config_offline=true -e npm_config_cache=/work/t/npm "$image" bash -euc '
    sha256sum -c /opt/rc-locks
    cp -r /opt/rc-npm /work/t/npm
    npm --prefix frontend ci --offline --no-audit --no-fund
    npm --prefix frontend run build
    cd rust
    for t in x86_64-pc-windows-gnu aarch64-apple-darwin; do
      export CARGO_TARGET_DIR=/work/target/$t CARGO_BUILD_TARGET=$t
      cargo check --frozen --all-targets
      cargo build --frozen --message-format=json-render-diagnostics > "/work/$t.main"
      cargo test --frozen --no-run --message-format=json-render-diagnostics > "/work/$t.test"
    done
  '
.venv/bin/python -B - "$work" "$cache" "$sha" <<'PY'
from hashlib import file_digest
import json
import mmap
from pathlib import Path
import struct
import sys

work, cache = map(Path, sys.argv[1:3])
index = (work / "src/frontend/dist/index.html").read_bytes()


def check(value, reason):
    if not value:
        raise SystemExit(reason)


def inspect(path, target, mode):
    with path.open("rb") as file, mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ) as data:
        if target.startswith("x86"):
            offset = struct.unpack_from("<I", data, 60)[0]
            check(data[:2] == b"MZ" and data[offset:offset+4] == b"PE\0\0", "Missing PE")
            check(struct.unpack_from("<H", data, offset + 4)[0] == 0x8664, "Wrong PE CPU")
            check(struct.unpack_from("<H", data, offset + 24)[0] == 0x20B, "Not PE32+")
        else:
            header = struct.unpack_from("<8I", data)
            check(header[:2] == (0xFEEDFACF, 0x0100000C), "Wrong Mach-O CPU")
            check(header[3] == 2 and header[6] & 1, "Expected linked executable")
            offset, version, libraries = 32, None, []
            for _ in range(header[4]):
                command, size = struct.unpack_from("<2I", data, offset)
                check(size >= 8 and offset + size <= len(data), "Bad Mach-O command")
                if command == 0x32:
                    version = struct.unpack_from("<2I", data, offset + 8)
                if command in (12, 0x80000018):
                    libraries.append(data[offset+24:offset+size].rstrip(b"\0").decode())
                offset += size
            check(version == (1, 13 << 16), "Expected macOS 13.0 deployment target")
            check("/usr/lib/libSystem.B.dylib" in libraries, "Missing libSystem")
            print("macOS 13.0", *libraries)
        if mode == "main":
            check(bool(index) and data.find(index) >= 0, "Missing embedded home page")
            check(data.find(sys.argv[3].encode()) >= 0, "Missing build commit")
        print(target, mode, len(data), file_digest(file, "sha256").hexdigest())


for target in ("x86_64-pc-windows-gnu", "aarch64-apple-darwin"):
    for mode in ("main", "test"):
        events = map(json.loads, (work / f"{target}.{mode}").read_text().splitlines())
        paths = [
            Path(event["executable"]).relative_to("/work/target")
            for event in events
            if event.get("reason") == "compiler-artifact" and event.get("executable")
            and event["target"]["name"] == "codex-rc" and event["profile"]["test"] == (mode == "test")
        ]
        check(len(paths) == 1 and paths[0].parts[:2] == (target, target), "Unexpected Cargo output")
        inspect(cache / paths[0], target, mode)
PY
