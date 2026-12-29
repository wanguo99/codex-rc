#!/usr/bin/env bash
set -euo pipefail
trap 'echo "::error file=scripts/container-job.sh,line=$LINENO::Failed at line $LINENO (exit $?)" >&2' ERR
umask 077
export PATH=/work/venv/bin:$PATH PYTHONPATH=/work/src/backend
export PLAYWRIGHT_BROWSERS_PATH=/work/browsers
base=$PORTABLE_BASELINE
source scripts/build-selection.sh
select_implementation "$MODE" "--frontend=${RC_FRONTEND:?}" "--backend=${RC_BACKEND:?}"
[[ $1 == install || $1 == "$MODE" ]] && [[ $web == "$RC_TEST_FRONTEND" ]] || exit 2
out=/work/result
report=$out/frontend-source.json
sqlite=/opt/sqlite/libsqlite3.so.0
if [[ $1 == install ]]; then
  unset PYTHONPATH
  python -m venv /work/venv
  export PIP_CACHE_DIR=/cache/pip npm_config_cache=/cache/npm npm_config_prefer_offline=true
  deps=(-r requirements.lock -r requirements-package-probe.txt)
  if [[ $MODE == test ]]; then deps+=(-r requirements-dev.txt); fi
  if [[ ${OFFLINE:-0} == 1 ]]; then
    sed '/^--find-links /d' requirements.lock > /work/offline.lock
    deps[1]=/work/offline.lock
    export PIP_NO_INDEX=1 PIP_FIND_LINKS=/cache/wheels npm_config_offline=true
  fi
  python -m pip install --disable-pip-version-check "${deps[@]}"
  if [[ $MODE == package ]]; then
    # Keep test clients out of the environment inspected by PyInstaller.
    python -m pip install --disable-pip-version-check --no-deps --target /work/test-client -r requirements-test.txt
  fi
  python -m pip check
  npm --prefix "$web" ci --no-audit --no-fund
  if [[ $MODE == package ]]; then
    git worktree add --detach /work/previous "$base"
    npm --prefix /work/previous/frontend ci --no-audit --no-fund
  fi
  if [[ $MODE == package || $MODE == test ]]; then
    PLAYWRIGHT_BROWSERS_PATH=/cache/browsers "$web/node_modules/.bin/playwright" install --only-shell chromium
    cp -a /cache/browsers /work/browsers
  fi
  exit 0
fi
python -c 'import sqlite3; assert sqlite3.sqlite_version == "3.54.1"'
if [[ $1 == test ]]; then
  python -B scripts/audit-dependencies.py
  ruff check backend tests scripts
  ruff format --check backend tests scripts
  python -B -W error -m unittest discover -b -s tests -v
  if [[ $web == rust-frontend ]]; then
    PYTHONPATH="$PYTHONPATH:tests:scripts" python -B -W error -m unittest discover -b \
      -s scripts/frontend_acceptance -p 'test_obs03*.py'
    PYTHONPATH="$PYTHONPATH:tests:scripts" python -B -W error -m unittest discover -b -s scripts/frontend_acceptance -p 'test_fe13_*.py'
  fi
  python -B scripts/export-openapi.py
  python scripts/check-api-compat.py
  git diff --exit-code docs/api-v2.json docs/events-v2.json
  npm --prefix "$web" run api:generate
  git diff --exit-code "$web/src/generated-api-v2.ts"
  npm --prefix "$web" audit --omit=dev
  tasks=(format:check test:domain test:session-list test:auth-coordinator test:auth-inventory test:assets
    test:fixture-assets build quality:budget)
  if [[ $web == rust-frontend ]]; then
    # quality:performance includes the three-sample auth baseline.
    export RC_TIMELINE_HEAP=1
    tasks+=(quality:types quality:architecture test:matrix test:build-dependencies test:interactions
      test:http test:recovery test:runtime test:performance-limits quality:performance test:timeline
      test:breakpoints test:rail-focus test:settings-accessibility test:workspace-resources test:workspace-boundaries)
  else
    tasks+=(test:auth-baseline)
  fi
  tasks+=(test:interaction-performance test:interaction-latency test:accessibility)
  for task in "${tasks[@]}"; do
    npm --prefix "$web" run "$task" || { echo "::error file=$web/package.json::Failed npm task: $task"; exit 1; }
  done
  python -B scripts/frontend_artifacts.py "$frontend" "$MODE" "$report"
  run_tap_suite() {
    local task=$1 report=$2
    npm --prefix "$web" run "$task" 2>&1 | tee "$out/$report.tap" || { touch "$out/$report.failed"; exit 1; }
  }
  run_tap_suite test:operations operations
  if [[ $web == rust-frontend ]]; then
    run_tap_suite test:conversation conversation
    run_tap_suite test:tasks tasks
    run_tap_suite test:task-review task-review
    run_tap_suite test:usage usage
    run_tap_suite test:delta delta
    run_tap_suite test:review review
    run_tap_suite test:fe13 fe13
    PYTHONPATH="$PYTHONPATH:tests" python -B -W error scripts/frontend_acceptance/pair_legacy.py
  fi
  PLAYWRIGHT_BROWSER=chromium python -B -W error scripts/test-shared-login.py --terminal
  PYTHONPATH="$PYTHONPATH:tests" python -B -W error scripts/probe-browser-receipts.py
  if [[ $web == rust-frontend ]]; then
    PYTHONPATH="$PYTHONPATH:tests:scripts" python -B -W error scripts/frontend_acceptance/pair_probe.py --frontend "$web"
  fi
  run_tap_suite test:workspace:domains workspace-domains
  npm --prefix "$web" run test:browser 2>&1 | tee "$out/browser.log" || { touch "$out/browser.failed"; exit 1; }
  exit 0
fi
VITE_CODEX_RC_BUILD="$sha" npm --prefix "$web" run build
npm --prefix "$web" run quality:budget
python -B scripts/frontend_artifacts.py "$frontend" "$MODE" "$report"
python scripts/check-api-compat.py
if [[ $1 == build ]]; then
  python scripts/build-platform-probe.py /work/native --service --sqlite-library "$sqlite"
  python -B scripts/frontend_artifacts.py "$frontend" "$MODE" "$report" --binary /work/native/codex-rc
  cp /work/native/{codex-rc,evidence.json} "$out/"
  exit 0
fi
prior=/work/previous
if [[ $1 == package ]]; then
  VITE_CODEX_RC_BUILD="$base" npm --prefix "$prior/frontend" run build
  prior=/work/previous/frontend/dist
fi
recovery=()
if [[ $1 == update ]]; then
  for file in /work/recovery-*.commit; do
    [[ -f "$file" ]] || continue
    recovery+=("${file%.commit}" "$(cat "$file")")
  done
fi
node "$web/scripts/prepare-portable-release.mjs" "$prior" frontend/dist "$base" "$sha" "${recovery[@]}"
if [[ $1 == package ]]; then
  node "$web/tests/portable-upgrade.mjs" "$prior" frontend/dist
  PYTHONPATH="/work/test-client:$PYTHONPATH" python -B -W error -m unittest discover -b -s tests -q
  PYTHONPATH=/work/previous/backend python scripts/build-platform-probe.py /work/baseline --source /work/previous --service --sqlite-library "$sqlite"
  mkdir "$out/baseline-bin"
  cp /work/baseline/codex-rc "$out/baseline-bin/"
fi
python scripts/build-platform-probe.py /work/native --candidate --sqlite-library "$sqlite"
mkdir -p "$out/release-bin" "$out/frontend/dist"
cp /work/native/{codex-rc-linux-amd64,evidence.json} "$out/release-bin/"
cp frontend/dist/portable-release.json "$out/frontend/dist/"
binary=$out/release-bin/codex-rc-linux-amd64
python -B scripts/frontend_artifacts.py "$frontend" "$MODE" "$report" --binary "$binary"
python scripts/inventory-linux-candidate.py "$out/release-bin" "$out/component-inventory.json" --web "$web"
if [[ $1 == package ]]; then python scripts/collect-release-notices.py "$out" --web "$web"; fi
if [[ $1 == package ]]; then
  python -B scripts/portable-bundle-smoke.py "$out/baseline-bin/codex-rc" --replacement "$binary" --manifest frontend/dist/portable-release.json
fi
python -B scripts/portable-bundle-smoke.py "$binary" --config-template examples/central.toml \
  --frontend-report "$out/frontend-embedded.json"
python scripts/assemble-linux-release.py "$out/release-bin" "$out/dist"
(cd "$out/dist" && sha256sum -c SHA256SUMS)
