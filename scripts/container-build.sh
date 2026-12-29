#!/usr/bin/env bash
# Stage only committed objects. The container never sees the publisher's home or Git credentials.
set -euo pipefail
trap 'echo "::error file=scripts/container-build.sh,line=$LINENO::Failed at line $LINENO (exit $?)" >&2' ERR
umask 077
cd "$(dirname "$0")/.."
source scripts/build-selection.sh
select_implementation "$@"
[[ $(id -u) != 0 ]] || { echo 'Run as an ordinary user.' >&2; exit 1; }
sha=$(git rev-parse HEAD)
git diff --quiet HEAD -- || { echo 'Commit tracked changes before building.' >&2; exit 1; }
base=${PORTABLE_BASELINE:-7be4d14fe02e481562cd72bd9f836e92c7154103}
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
mkdir "$tmp/home" "$tmp/result"
git init -q "$tmp/src"
git -C "$tmp/src" fetch -q --no-tags "$PWD" "$sha"
git -C "$tmp/src" checkout -q --detach "$sha"
if [[ $mode == update ]]; then
  previous=$(realpath -e "${PREVIOUS_EXE:?provide the verified previous executable}")
  base=$("$previous" --package-info | python3 -c 'import json,sys; print(json.load(sys.stdin)["commit"])')
  "$previous" --export-public-assets "$tmp/previous"
  if [[ -n ${RECOVERY_EXE:-} ]]; then
    IFS=: read -ra sources <<< "$RECOVERY_EXE"
    (( ${#sources[@]} <= 3 ))
    ancestor=$base
    for i in "${!sources[@]}"; do
      recovery=$(realpath -e "${sources[i]}")
      source_id=$("$recovery" --package-info | python3 -c 'import json,sys; print(json.load(sys.stdin)["commit"])')
      [[ $source_id =~ ^[0-9a-f]{40}$ && $source_id != "$ancestor" ]]
      git merge-base --is-ancestor "$source_id" "$ancestor"
      "$recovery" --export-public-assets "$tmp/recovery-$i"
      echo "$source_id" > "$tmp/recovery-$i.commit"
      ancestor=$source_id
    done
  fi
fi
if [[ $mode == package || $mode == update ]]; then
  [[ $base =~ ^[0-9a-f]{40}$ && $base != "$sha" ]] && git merge-base --is-ancestor "$base" "$sha" || exit 1
fi
printf 'root:x:0:0:root:/root:/bin/bash\nbuilder:x:%s:%s:builder:/work/home:/bin/bash\n' "$(id -u)" "$(id -g)" > "$tmp/passwd"
args=(--rm --platform linux/amd64 --user "$(id -u):$(id -g)" --cap-drop=ALL --security-opt=no-new-privileges
  --mount "type=bind,src=$tmp,dst=/work" --mount "type=bind,src=$tmp/passwd,dst=/etc/passwd,readonly"
  --shm-size=1g -w /work/src -e HOME=/work/home -e PORTABLE_BASELINE="$base" -e MODE="$mode" -e RC_TEST_FRONTEND="$web"
  -e RC_FRONTEND="$frontend" -e RC_BACKEND="$backend")
if [[ ${PREPARE_BUILDER:-0} == 1 ]]; then bash scripts/build-image.sh; fi
image=$(docker image inspect --format '{{.Id}}' codex-rc-builder:local)
echo "Building $sha ($group $mode) with $image"
cache="$PWD/.local/builder/downloads"
mkdir -p "$cache"
install_args=(-e OFFLINE)
if [[ ${OFFLINE:-0} == 1 ]]; then install_args+=(--network none); fi
docker run "${args[@]}" "${install_args[@]}" --mount "type=bind,src=$cache,dst=/cache" "$image" bash scripts/container-job.sh install
if [[ $mode == test ]]; then
  parent=${RUNNER_TEMP:-$PWD/.local/test-reports}
  reports="$parent/$sha/$group/$mode"
  mkdir -p "$reports"
  logs=$(mktemp -d "$reports/run.XXXXXXXX")
  echo "Reports: $logs"
  if [[ -n ${GITHUB_OUTPUT:-} ]]; then echo "logs=$logs" >> "$GITHUB_OUTPUT"; fi
  status=0
  docker run "${args[@]}" "$image" bash scripts/container-job.sh test || status=$?
  for log in "$tmp"/result/*.{tap,log,failed,json}; do
    if [[ -f $log ]]; then cp "$log" "$logs/"; fi
  done
  if [[ -n ${GITHUB_OUTPUT:-} ]]; then
    for step in operations conversation tasks task-review usage delta review fe13 workspace-domains browser; do
      if [[ -f $tmp/result/$step.failed ]]; then echo "failed=$step" >> "$GITHUB_OUTPUT"; fi
    done
  fi
  if (( ! explicit )); then
    for log in operations.tap workspace-domains.tap browser.log; do
      if [[ -f $logs/$log ]]; then cp "$logs/$log" "$parent/"; fi
    done
  fi
  exit "$status"
fi
docker run "${args[@]}" --network none "$image" bash scripts/container-job.sh "$mode"
if [[ $mode == update ]]; then
  # The preceding executable may require a newer glibc than the build image.
  PYTHONPATH=backend "${PYTHON:-.venv/bin/python}" -B scripts/portable-bundle-smoke.py "$previous" \
    --replacement "$tmp/result/release-bin/codex-rc-linux-amd64" --manifest "$tmp/result/frontend/dist/portable-release.json"
fi
mkdir -p "$(dirname "$out")"
mv -nT "$tmp/result" "$out"
if [[ -d $tmp/result ]]; then echo "Output already exists: $out" >&2; exit 1; fi
echo "Output: $out"
