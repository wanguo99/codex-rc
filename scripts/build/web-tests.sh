# Internal browser suites, run only in the isolated test-frontend job.
set -euo pipefail
out=/work/result
web=$RC_TEST_FRONTEND
run_suite() {
  local task=$1 report=$2
  npm --prefix "$web" run "$task" 2>&1 | tee "$out/$report.tap" || { touch "$out/$report.failed"; exit 1; }
}
tasks=(format:check)
if [[ $WEB_VARIANT == rust-frontend ]]; then
  export RC_TIMELINE_HEAP=1
  PYTHONPATH="$PYTHONPATH:tests:scripts" python -B -W error -m unittest discover -b -s scripts/frontend_acceptance -p 'test_obs03*.py'
  if [[ $web == rust-frontend ]]; then
    PYTHONPATH="$PYTHONPATH:tests:scripts:scripts/frontend_acceptance" python -B -W error -m unittest -b \
      test_fe13_lab test_fe13_build.AssetAssembly
    tasks+=(quality:types test:http test:recovery test:runtime)
  fi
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
  tasks+=(typecheck)
  if [[ $web == frontend ]]; then tasks+=(quality:types); fi
  node scripts/build/rust_candidate_assets.mjs "$web" > "$out/precompression.json"
fi
for task in "${tasks[@]}"; do
  npm --prefix "$web" run "$task" || { echo "::error file=frontend/package.json::Failed npm task: $task"; exit 1; }
done
run_suite test:operations operations
if [[ $WEB_VARIANT == rust-frontend ]]; then
  for suite in conversation tasks task-review usage delta review; do run_suite "test:$suite" "$suite"; done
  if [[ $web == rust-frontend ]]; then run_suite test:fe13 fe13; fi
  PYTHONPATH="$PYTHONPATH:tests" python -B -W error scripts/frontend_acceptance/pair_legacy.py
fi
PLAYWRIGHT_BROWSER=chromium python -B -W error scripts/test-shared-login.py --terminal
PYTHONPATH="$PYTHONPATH:tests" python -B -W error scripts/probe-browser-receipts.py
if [[ $WEB_VARIANT == rust-frontend ]]; then
  args=()
  if [[ $web == rust-frontend ]]; then args+=(--frontend "$web"); fi
  PYTHONPATH="$PYTHONPATH:tests:scripts" python -B -W error scripts/frontend_acceptance/pair_probe.py "${args[@]}"
fi
run_suite test:workspace:domains workspace-domains
npm --prefix "$web" run test:browser 2>&1 | tee "$out/browser.log" || { touch "$out/browser.failed"; exit 1; }
