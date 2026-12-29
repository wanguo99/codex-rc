#!/usr/bin/env bash
# Resolve a pair of selectors to a tracked Devtool profile. No build or config writes.
set -euo pipefail
cd "$(dirname "$0")/.."
frontend=
backend=
for arg in "$@"; do
  case "$arg" in
    --frontend=origin|--frontend=rust)
      [[ -z $frontend ]] || { echo 'Duplicate --frontend.' >&2; exit 2; }
      frontend=${arg#*=} ;;
    --backend=origin|--backend=rust)
      [[ -z $backend ]] || { echo 'Duplicate --backend.' >&2; exit 2; }
      backend=${arg#*=} ;;
    *) echo 'Expected --frontend=origin|rust and --backend=origin|rust.' >&2; exit 2 ;;
  esac
done
frontend=${frontend:-origin}
backend=${backend:-origin}
profile="config-$backend-backend-$frontend-frontend"
web=frontend
if [[ $frontend == rust ]]; then web=rust-frontend; fi
server=backend
inputs=(backend/codex_rc/__init__.py requirements.lock)
if [[ $backend == rust ]]; then
  server=rust-backend
  inputs=(rust-backend/Cargo.toml rust-backend/Cargo.lock)
fi
for dir in "$web" "$server" configs configs/build; do
  [[ ! -L $dir ]] || { echo "Linked implementation or config: $dir" >&2; exit 2; }
done
for file in "$web"/{package.json,package-lock.json,index.html,src/main.ts} "${inputs[@]}" "configs/build/$profile.toml"; do
  if [[ ! -f $file || -L $file ]] || ! git cat-file -e "HEAD:$file" 2>/dev/null; then
    echo "Missing committed source, lockfile or profile: $file" >&2
    exit 2
  fi
done
printf '%s\n' "$profile"
