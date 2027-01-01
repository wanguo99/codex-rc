#!/usr/bin/env bash
# Usage: bash tools/regress.sh LAB [suite ...]. Only synthetic fixtures.
set -euo pipefail
umask 077
here=$(cd -- "$(dirname -- "$0")" && pwd)
lab=$(realpath "$1")
shift
python3 -B -c 'import sys; sys.path.insert(0,sys.argv[1]);from snapshot import check_area; check_area(sys.argv[2])' "$here" "$lab"
cd "$lab/run"
export RC_INVENTORY_LAB="$lab" PYTHONDONTWRITEBYTECODE=1
unset CODEX_RC_TIMELINE_ASSETS CODEX_RC_ECHO_ASSETS CODEX_RC_SCREENSHOT_DIR MENU_SHOT
unset PLAYWRIGHT_BROWSER_EXECUTABLE PLAYWRIGHT_CHROMIUM_EXECUTABLE
mkdir -p "$lab/logs" "$lab/coverage"
run() {
  local suite=$1
  shift
  echo "Running $suite"
  local coverage
  coverage=$(mktemp -d "$lab/coverage/$suite.XXXXXXXX")
  export NODE_V8_COVERAGE="$coverage" RC_INVENTORY_SUITE="$suite"
  export NODE_OPTIONS="--import=file://$here/observe.mjs"
  printf '%s\n' "${coverage##*/}" > "$lab/logs/$suite.coverage"
  python3 -B "$here/stamps.py" "$suite" > "$coverage/source"
  if "$@" > "$lab/logs/$suite.log" 2>&1 && [[ "$(cat "$coverage/source")" = "$(python3 -B "$here/stamps.py" "$suite")" ]]; then
    echo "PASS $suite"
    echo "PASS $suite" >> "$lab/logs/$suite.log"
  else
    echo "FAIL $suite"
    tail -40 "$lab/logs/$suite.log"
    return 1
  fi
}
if [[ -f "$lab/observation-only" ]]; then
  export RC_INVENTORY_OBSERVE=1
  if [[ $# -eq 0 ]]; then
    set -- workspace extra operations browser
  fi
else
  unset RC_INVENTORY_OBSERVE
fi
export PLAYWRIGHT_BROWSER=chromium
if [[ $# -eq 0 ]]; then
  set -- unit workspace browser operations accessibility auth python fixtures routes webkit firefox history performance extra
fi
for group in "$@"; do
  case "$group" in
    unit)
      for task in typecheck test:domain test:session-list test:auth-coordinator test:auth-inventory test:assets test:fixture-assets quality:budget; do
        run "$task" npm --prefix frontend run "$task"
      done ;;
    workspace) run workspace npm --prefix frontend run test:workspace:domains ;;
    browser|operations|accessibility) run "$group" npm --prefix frontend run "test:$group" ;;
    auth) run auth npm --prefix frontend run test:auth-baseline ;;
    python)
      PYTHONPATH=backend run login "$lab/venv/bin/python" -B -W error scripts/test-shared-login.py --terminal
      PYTHONPATH=backend:tests run receipts "$lab/venv/bin/python" -B -W error scripts/probe-browser-receipts.py -v ;;
    routes) PYTHONPATH=backend:tests:"$here/../tests" run routes "$lab/venv/bin/python" -B "$here/python_evidence.py" ;;
    fixtures) PYTHONPATH=backend:tests run fixtures "$lab/venv/bin/python" -B "$here/python_evidence.py" ;;
    webkit|firefox)
      PLAYWRIGHT_BROWSER="$group" run "$group" node --test --test-concurrency=1 \
        --test-name-pattern='flowcharts|separate question cards|dismiss only one|reorder persist|mobile row refreshes|narrow touchscreen drag|keyboard|another device toggles|fullscreen preserves|active pages|mobile transcript tap|stale slot|session menu:|session slots:|session touch:|opening a chat preserves|mobile list keeps update|redrafting an idle goal|a new turn before replacement|reveal the same scrolled menu|floating and composer switches|a right swipe follows|active goal time ticks|ending a turn refreshes|plan window: dismiss on' \
        frontend/tests/workspace-domains.mjs
      PLAYWRIGHT_BROWSER="$group" run "$group-landscape" npm --prefix frontend run test:landscape ;;
    extra) run extra node --test --test-concurrency=1 "$here"/../tests/*.test.mjs ;;
    case-*)
      suite=${group#case-}
      [[ $suite =~ ^[a-z0-9-]+$ ]] || exit 2
      run "$group" node --test --test-concurrency=1 "$here/../tests/$suite.test.mjs" ;;
    history)
      RC_TIMELINE_FULL_HISTORY=1 run history node --test --test-concurrency=1 frontend/tests/workspace/history-window.mjs ;;
    performance)
      run interaction npm --prefix frontend run test:interaction-performance
      run latency npm --prefix frontend run test:interaction-latency
      run timeline npm --prefix frontend run test:timeline ;;
    *) echo "Unknown suite $group" >&2; exit 2 ;;
  esac
done
