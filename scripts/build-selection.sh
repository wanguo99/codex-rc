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
  # Formal C/D profiles share rust/. Pinned trials use the historical
  # rust-backend/ layout, never a fallback for a missing checkout.
  server=rust
  if [[ -f versions.json ]]; then server=rust-backend; fi
  if [[ ( -e rust || -L rust ) && ( -e rust-backend || -L rust-backend ) ]]; then
    echo 'Ambiguous Rust sources.' >&2
    exit 2
  fi
  inputs=("$server/Cargo.toml" "$server/Cargo.lock")
fi
for dir in "$web" "$server" configs configs/build; do
  [[ ! -L $dir ]] || { echo "Linked implementation or config: $dir" >&2; exit 2; }
done
configs=(configs/build/build-baseline.toml configs/build/config-origin-backend-origin-frontend.toml)
if [[ $backend == rust ]]; then configs+=(configs/build/config-rust-backend-origin-frontend.toml); fi
if [[ $frontend == rust ]]; then configs+=("configs/build/$profile.toml"); fi
for file in "$web"/{package.json,package-lock.json,index.html,src/main.ts} "${inputs[@]}" "${configs[@]}"; do
  if [[ ! -f $file || -L $file ]] || ! git cat-file -e "HEAD:$file" 2>/dev/null; then
    echo "Missing committed source, lockfile or profile: $file" >&2
    exit 2
  fi
done
printf '%s\n' "$profile"
