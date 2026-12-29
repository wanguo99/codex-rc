#!/usr/bin/env bash
# Private compatibility build only. Never install this cross-branch binary.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
[[ $(id -u) != 0 && ${1:-} =~ ^[0-9a-f]{40}$ ]] || {
  echo 'Pass the full main commit, optionally followed by --case rust or --case python.' >&2
  exit 2
}
reference=$1
shift
git merge-base --is-ancestor "$reference" refs/remotes/origin/main
browsers=${PLAYWRIGHT_BROWSERS_PATH:-$PWD/.local/verify/browser}
[[ -d $browsers && -x .venv/bin/python ]]
image=$(docker image inspect --format '{{.Id}}' codex-rc-rust-builder:1.101.0)
private=$(mktemp -d)
trap 'rm -rf -- "$private"' EXIT
git archive "$reference" -- frontend backend tests docs/api-v2.json docs/events-v2.json |
  tar -xf - -C "$private"
mkdir "$private/rust" "$private/scripts" "$private/.venv"
cp -r rust/Cargo.{toml,lock} rust/src "$private/rust/"
printf 'root:x:0:0:root:/root:/bin/bash\nfixture:x:%s:%s:fixture:/tmp/home:/bin/bash\n' \
  "$(id -u)" "$(id -g)" > "$private/passwd"
docker run --rm --pull never --network none --user "$(id -u):$(id -g)" --cap-drop=ALL \
  --security-opt=no-new-privileges --mount "type=bind,src=$private,dst=/work/src" \
  --mount "type=bind,src=$private/passwd,dst=/etc/passwd,readonly" \
  -e CARGO_NET_OFFLINE=true -e CARGO_BUILD_JOBS=8 -e npm_config_offline=true \
  -e HOME=/tmp/home -e CODEX_RC_WEB_COMMIT="$reference" -e CODEX_RC_BUILD_PROFILE=dev \
  -w /work/src "$image" bash -euc '
    mkdir -m 700 /tmp/home
    sha256sum -c /opt/rc-locks
    cp -r /opt/rc-npm /tmp/npm
    npm --prefix frontend ci --offline --no-audit --no-fund
    npm --prefix frontend run build
    cd rust
    cargo build --frozen --quiet
    target/debug/codex-rc --package-info
  '
env -i PATH=/usr/bin:/bin LANG=C.UTF-8 bwrap --unshare-net --die-with-parent \
  --ro-bind /usr /usr --ro-bind /bin /bin --ro-bind /lib /lib --ro-bind /lib64 /lib64 \
  --ro-bind /etc /etc --tmpfs /etc/ssh --ro-bind "$private/passwd" /etc/passwd \
  --proc /proc --dev /dev --tmpfs /tmp --dir /tmp/home \
  --ro-bind "$private" /work/src --ro-bind "$PWD/scripts" /work/src/scripts \
  --ro-bind "$PWD/.venv" /work/src/.venv --ro-bind "$browsers" /work/browsers \
  --setenv HOME /tmp/home --setenv PLAYWRIGHT_BROWSERS_PATH /work/browsers \
  --setenv PYTHONPATH /work/src/backend:/work/src/tests:/work/src/scripts \
  --chdir /work/src -- .venv/bin/python -B -u scripts/test_rust_plan_browser.py \
    rust/target/debug/codex-rc --dist frontend/dist "$@"
