# Internal, network-disabled package job. The current frontend is already built.
set -euo pipefail
out=/work/result
sqlite=/opt/sqlite/libsqlite3.so.0
if [[ $MODE == package ]]; then
  node "$WEB/tests/portable-upgrade.mjs" "$PRIOR" "$WEB/dist"
  # Recheck the retained Web tree without the development virtual environment.
  PYTHONPATH="/work/test-client:$PYTHONPATH" python -B -W error -m scripts.build.python_tests
  PYTHONPATH=/work/previous/backend python scripts/build-platform-probe.py /work/baseline \
    --source /work/previous --service --sqlite-library "$sqlite"
  mkdir "$out/baseline-bin"
  cp /work/baseline/codex-rc "$out/baseline-bin/"
fi
python scripts/build-platform-probe.py /work/native --candidate --frontend "$WEB" --sqlite-library "$sqlite"
mkdir -p "$out/release-bin" "$out/frontend/dist"
cp /work/native/{codex-rc-linux-amd64,evidence.json} "$out/release-bin/"
cp "$WEB/dist/portable-release.json" "$out/frontend/dist/"
binary=$out/release-bin/codex-rc-linux-amd64
python scripts/inventory-linux-candidate.py "$out/release-bin" "$out/component-inventory.json" --frontend "$WEB"
if [[ $MODE == package ]]; then python scripts/collect-release-notices.py "$out" --frontend "$WEB"; fi
python -B scripts/portable-bundle-smoke.py "$binary" --config-template examples/central.toml \
  --assets-manifest /work/staged-assets.json
python scripts/assemble-linux-release.py "$out/release-bin" "$out/dist"
(cd "$out/dist" && sha256sum -c SHA256SUMS)
