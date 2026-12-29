#!/usr/bin/env bash
# Shared by the host wrapper and the isolated Linux job. Never fetch an implementation.
select_implementation() {
  mode=${1:-}
  case "$mode" in
    test|build|package|update) shift ;;
    *) echo 'Expected test, build, package or update.' >&2; return 2 ;;
  esac
  local arg
  frontend=
  backend=
  explicit=$#
  for arg in "$@"; do
    case "$arg" in
      --frontend=origin|--frontend=rust)
        [[ -z $frontend ]] || { echo 'Duplicate --frontend.' >&2; return 2; }
        frontend=${arg#*=} ;;
      --backend=origin|--backend=rust)
        [[ -z $backend ]] || { echo 'Duplicate --backend.' >&2; return 2; }
        backend=${arg#*=} ;;
      *) echo 'Expected --frontend=origin|rust and --backend=origin|rust.' >&2; return 2 ;;
    esac
  done
  frontend=${frontend:-origin}
  backend=${backend:-origin}
  group="$frontend-$backend"
  web=frontend
  if [[ $frontend == rust ]]; then web=rust-frontend; fi
  if [[ $backend == rust ]]; then
    if [[ ! -f rust-backend/Cargo.toml || ! -f rust-backend/Cargo.lock ]]; then
      echo 'Missing rust-backend sources or lockfile for the selected combination.' >&2
    else
      echo "This frontend branch has no Rust server builder for $mode." >&2
    fi
    return 2
  fi
  local file
  for file in "$web"/{package.json,package-lock.json,index.html,src/main.ts} backend/codex_rc/__init__.py requirements.lock; do
    if [[ ! -f $file || -L $file ]] || ! git cat-file -e "HEAD:$file" 2>/dev/null; then
      echo "Missing committed source or lockfile: $file" >&2
      return 2
    fi
  done
  if [[ -L $web || -L backend || -L frontend ]]; then
    echo 'Implementation directories must not be symbolic links.' >&2
    return 2
  fi
  sha=$(git rev-parse --verify HEAD)
  local target="$sha/$mode"
  if (( explicit )); then target="$sha/$group/$mode"; fi
  out=${OUT:-$PWD/.local/artifacts/$target}
  if [[ $mode != test && ( -e $out || -L $out ) ]]; then
    echo "Output already exists: $out" >&2
    return 1
  fi
}

if [[ ${BASH_SOURCE[0]} == "$0" ]]; then
  set -euo pipefail
  cd "$(dirname "$0")/.."
  select_implementation "$@"
  printf '%s %s %s %s\n' "$mode" "$group" "$web" "$out"
fi
