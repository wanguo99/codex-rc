#!/usr/bin/env bash
# Export a Web-only source predecessor without changing any checkout or ref.
# The workflow reference selects a pin, never a local tag or an executable.
set -euo pipefail
source "$(dirname "$0")/rust_scratch.sh"
umask 077
[[ $(id -u) != 0 && ( $# == 5 || $# == 6 ) ]] || {
  echo 'Expected COMMIT REF FALLBACK PREVIOUS_COMMIT OUTPUT [EVENT]' >&2
  exit 2
}
sha=$1 ref=$2 fallback=$3 previous=$4 output=$5
[[ $sha =~ ^[0-9a-f]{40}$ && $previous =~ ^[0-9a-f]{40}$ ]]
tools=$(realpath -e "$(dirname "$0")")
export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null GIT_NO_LAZY_FETCH=1
[[ $(git rev-parse --verify HEAD) == "$sha" ]]
scratch=$(mktemp -d)
trap 'rm -r -- "$scratch"' EXIT
git init -q --template= --initial-branch=feature/rust-rc-backend "$scratch/history"
# Copy only objects reachable from this commit. Do not inherit remotes,
# alternate object directories, checkout hooks or replacement refs.
printf '%s\n' "$sha" | git --no-replace-objects -c protocol.allow=never pack-objects --revs --stdout |
  git -C "$scratch/history" index-pack --stdin --strict >/dev/null
git -C "$scratch/history" update-ref HEAD "$sha"
args=(--commit "$sha" --ref "$ref" --baseline "$fallback" --previous-commit "$previous" --output "$output")
if [[ $# == 6 ]]; then args+=(--event "$6"); fi
if [[ $previous == 91a7096a5f8d24a3277621ad53b84c1f2bfaa533 ]]; then
  args+=(--archive-sha256 5e712c90e397bd0a00dac3aec88c0390a35d6cdf641d07b2c78e8d69e2c027df)
fi
(cd "$scratch/history" && python3 -IB "$tools/rust_baseline_source.py" "${args[@]}")
[[ $(git rev-parse --verify HEAD) == "$sha" ]]
