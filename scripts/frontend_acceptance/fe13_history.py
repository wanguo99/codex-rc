"""Replay the historical matrix against the last checkout with the FE12 layout."""

import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
BASE = "013b64c14359afa1ff67cc3f2345e66a95a7ade4"


def replay():
    modules = ROOT / "rust-frontend/node_modules"
    version = json.loads((modules / "typescript/package.json").read_bytes())["version"]
    local = ROOT / ".local"
    local.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=local, prefix="fe13-history-") as directory:
        # Keep the original coordinates, assertions and ledger together. Old
        # locations must never be looked up in today's original frontend.
        with subprocess.Popen(["git", "archive", BASE], cwd=ROOT, stdout=subprocess.PIPE) as archive:
            subprocess.run(["tar", "-xf", "-", "-C", directory], stdin=archive.stdout, check=True)
            if archive.wait():
                raise RuntimeError(f"Cannot read history at {BASE}. Use a full checkout.")
        lab = Path(directory)
        lock = json.loads((lab / "frontend/package-lock.json").read_bytes())
        if lock["packages"]["node_modules/typescript"]["version"] != version:
            raise ValueError("Use the historical TypeScript version for matrix replay")
        env = os.environ | {"NODE_PATH": str(modules)}
        print(f"Historical FE11/12 replay at {BASE}", flush=True)
        for args in (
            [
                "-m",
                "unittest",
                "test_matrix",
                "test_hits",
                "test_case_groups",
                "test_observe_async",
                "test_condition_location",
            ],
            ["-m", "unittest", "discover", "-p", "test_fe11_*.py"],
            ["fe12_verify.py"],
        ):
            subprocess.run(
                [sys.executable, "-B", *args], cwd=lab / "scripts/frontend_acceptance", env=env, check=True
            )


if __name__ == "__main__":
    replay()
