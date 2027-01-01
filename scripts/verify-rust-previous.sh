#!/usr/bin/env bash
# Rebuild a historical release for private upgrade/rollback tests. Do not
# change the active tree, its Cargo files, or the installed program.
# Use NEW_OUTPUT_DIRECTORY/dist with the rollback fixtures' --previous-dist.
set -euo pipefail
umask 077
source "$(dirname "$0")/rust_scratch.sh"
cd "$(dirname "$0")/.."
[[ $(id -u) != 0 && $# == 2 && $1 =~ ^[0-9a-f]{40}$ && -n $2 && ! -e $2 && ! -L $2 ]] || {
  echo "usage: $0 COMMIT NEW_OUTPUT_DIRECTORY" >&2
  exit 2
}
scratch=$TMPDIR
output=$(realpath -ms -- "$2")
[[ $output != /tmp && $output != /tmp/* && $(realpath -m -- "$2") == "$output" && ! -e $output && ! -L $output ]] ||
  { echo 'Expected an unused, unlinked output outside /tmp.' >&2; exit 2; }
export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null GIT_OPTIONAL_LOCKS=0 GIT_NO_REPLACE_OBJECTS=1
export GIT_NO_LAZY_FETCH=1 GIT_TERMINAL_PROMPT=0 GIT_ALLOW_PROTOCOL=''
previous=$1
head=$(git rev-parse --verify 'HEAD^{commit}')
[[ $previous != "$head" && $(git rev-parse --verify "$previous^{commit}") == "$previous" ]]
git merge-base --is-ancestor "$previous" "$head"
web=$(git rev-parse --verify "$previous:frontend")
case "$previous" in
  ef5b9f3b43a66e22c54dca319376a4c3a36aec9e|225e08021ab950b3e31ae97158478b52a2b13f9a)
    [[ $web == f2c3f41aa11a334a8166046c2051eee7f9a6f8d3 ]]
    index=5d6993ae740a407c48076cff3ea2b5f6be11377cf6a01c8b0a2d293928370a79 ;;
  *) # Keep the previous same-Web contract for other historical builds.
    [[ $web == "$(git rev-parse --verify "$head:frontend")" ]] || { echo 'Unreviewed historical Web tree.' >&2; exit 2; }
    index='' ;;
esac
work=$(mktemp -d "$scratch/rc-previous.XXXXXXXX")
trap 'rm -r -- "$work"' EXIT
mkdir "$work"/{src,home,t,out,docker}
export HOME="$work/home" TMPDIR="$work/t" TMP="$work/t" TEMP="$work/t" RUST_TMPDIR="$work/t"
export DOCKER_CONFIG="$work/docker" XDG_CACHE_HOME="$work/t/cache"
image=$(docker image inspect --format '{{.Id}}' codex-rc-rust-builder:1.101.0)
[[ $image == sha256:9972c2f76f80ba852e2500af519e2095a92c3c384acb5606a237b852cc31fff4 ]]
inputs=(frontend rust/src rust/Cargo.toml rust/Cargo.lock)
for file in examples/rust-rc.toml scripts/github-release.pub; do
  if git cat-file -e "$previous:$file" 2>/dev/null; then inputs+=("$file"); fi
done
git archive --format=tar "$previous" -- "${inputs[@]}" > "$work/input.tar"
[[ $(git get-tar-commit-id < "$work/input.tar") == "$previous" ]]
tar -xf "$work/input.tar" -C "$work/src"
git ls-tree -rz "$previous" -- "${inputs[@]}" > "$work/tree"
python3 -IB - "$work" <<'PY'
import hashlib, pathlib, sys
work = pathlib.Path(sys.argv[1])
root = work / "src"
expected = {}
for record in (work / "tree").read_bytes().split(b"\0")[:-1]:
    meta, name = record.decode().split("\t", 1)
    mode, kind, oid = meta.split()
    if kind != "blob" or mode not in ("100644", "100755"):
        raise SystemExit("Unexpected historical source type")
    expected[name] = oid
actual = {}
for path in root.rglob("*"):
    if path.is_symlink() or not (path.is_file() or path.is_dir()):
        raise SystemExit("Invalid historical source")
    if path.is_file():
        data = path.read_bytes()
        actual[path.relative_to(root).as_posix()] = hashlib.sha1(
            f"blob {len(data)}\0".encode() + data, usedforsecurity=False
        ).hexdigest()
if actual != expected or any((root / p).exists() for p in ("frontend/dist", "frontend/node_modules", "rust/target")):
    raise SystemExit("Historical sources differ from the selected Git tree")
PY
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
    umask 077
    sha256sum -c /work/previous.sha256
    cp -r /opt/rc-npm /work/t/npm
    npm --prefix frontend ci --offline --no-audit --no-fund
    npm --prefix frontend run build
    cp -a frontend/dist /work/out/dist
    cd rust
    cargo build --release --frozen
    install -m 755 target/release/codex-rc /work/out/codex-rc
    cd /work/src
    sha256sum -c /work/previous.sha256
    diff -qr frontend/dist /work/out/dist
    cd /work/out
    ./codex-rc --package-info > package-info.json
  '
# These two revisions predate commit and asset digests in --package-info.
# Bind the clean files to the actual RustEmbed bytes before exporting them.
python3 -IB - "$work/out" "$previous" "$web" "$index" "$image" <<'PY'
import hashlib, json, pathlib, sys
folder, commit, tree, expected_index, image = sys.argv[1:]
root = pathlib.Path(folder)
dist = root / "dist"
if root.is_symlink() or {p.name for p in root.iterdir()} != {"codex-rc", "package-info.json", "dist"}:
    raise SystemExit("Unexpected build output")
files = {}
for p in sorted(root.rglob("*")):
    if p.is_symlink() or not (p.is_file() or p.is_dir()):
        raise SystemExit("Non-regular build output")
    if p.is_file():
        files[p.relative_to(root).as_posix()] = hashlib.sha256(p.read_bytes()).hexdigest()
info = json.loads((root / "package-info.json").read_bytes())
if (info.get("os"), info.get("arch"), info.get("apiVersion")) != ("linux", "x86_64", 2):
    raise SystemExit("Wrong historical package")
if expected_index and (files.get("dist/index.html"), info.get("version"), info.get("schemaVersion")) != (expected_index, "0.0.4", 25):
    raise SystemExit("Historical workbench or schema mismatch")
binary = (root / "codex-rc").read_bytes()
if not binary.startswith(b"\x7fELF") or not {"dist/index.html", "dist/sw.js"} <= files.keys():
    raise SystemExit("Incomplete historical build")
for name in files:
    if name.startswith("dist/"):
        data = (root / name).read_bytes()
        if not data or data not in binary or name == "dist/portable-release.json":
            raise SystemExit("Unexpected or missing embedded file: " + name)
proof = json.dumps(dict(commit=commit, frontendTree=tree, image=image, files=files), sort_keys=True) + "\n"
(root / "previous.json").write_text(proof)
files["previous.json"] = hashlib.sha256(proof.encode()).hexdigest()
with (root / "SHA256SUMS").open("x") as output:
    for name, digest in files.items():
        print(f"{digest}  {name}", file=output)
PY
(cd "$work/out" && sha256sum -c --quiet SHA256SUMS)
mkdir -p -- "$(dirname "$output")"
mkdir -m 700 -- "$output"
cp -a -- "$work/out/." "$output/"
(cd "$output" && sha256sum -c --quiet SHA256SUMS && cat package-info.json)
printf 'Previous %s Web tree %s dist %s/dist\n' "$previous" "$web" "$output"
