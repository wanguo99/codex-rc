# Internal browser suites, run only in the isolated test-frontend job.
set -euo pipefail
out=/work/result
run_suite() {
  local task=$1 report=$2
  npm --prefix frontend run "$task" 2>&1 | tee "$out/$report.tap" || { touch "$out/$report.failed"; exit 1; }
}
tasks=(format:check)
if [[ $WEB_VARIANT == rust-frontend ]]; then
  export RC_TIMELINE_HEAP=1
  PYTHONPATH="$PYTHONPATH:tests:scripts" python -B -W error -m unittest discover -b -s scripts/frontend_acceptance -p 'test_obs03*.py'
  tasks+=(quality:architecture test:matrix test:build-dependencies test:domain test:session-list test:interactions
          test:auth-coordinator test:auth-inventory test:assets test:fixture-assets quality:budget
          test:performance-limits quality:performance test:timeline test:interaction-performance
          test:interaction-latency test:accessibility test:breakpoints test:rail-focus test:settings-accessibility
          test:workspace-resources test:workspace-boundaries)
else
  tasks+=(test:domain test:session-list test:auth-coordinator test:auth-inventory test:assets
          test:fixture-assets quality:budget test:auth-baseline test:interaction-performance
          test:interaction-latency test:accessibility)
fi
if [[ $BACKEND_VARIANT == rust-backend ]]; then
  tasks+=(typecheck quality:types)
  node scripts/build/rust_candidate_assets.mjs frontend > "$out/precompression.json"
fi
for task in "${tasks[@]}"; do
  npm --prefix frontend run "$task" || { echo "::error file=frontend/package.json::Failed npm task: $task"; exit 1; }
done
run_suite test:operations operations
if [[ $WEB_VARIANT == rust-frontend ]]; then
  for suite in conversation tasks task-review usage delta review; do run_suite "test:$suite" "$suite"; done
  PYTHONPATH="$PYTHONPATH:tests" python -B -W error scripts/frontend_acceptance/pair_legacy.py
fi
PLAYWRIGHT_BROWSER=chromium python -B -W error scripts/test-shared-login.py --terminal
PYTHONPATH="$PYTHONPATH:tests" python -B -W error scripts/probe-browser-receipts.py
if [[ $WEB_VARIANT == rust-frontend ]]; then
  PYTHONPATH="$PYTHONPATH:tests:scripts" python -B -W error scripts/frontend_acceptance/pair_probe.py
fi
run_suite test:workspace:domains workspace-domains
npm --prefix frontend run test:browser 2>&1 | tee "$out/browser.log" || { touch "$out/browser.failed"; exit 1; }
