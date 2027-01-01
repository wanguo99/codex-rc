"""Run follow-up scenario checks without rebuilding or replaying the larger Chromium set."""

from hashlib import sha256
import os
from pathlib import Path
import subprocess
from secrets import token_hex

from contracts import TOOLS, require
from snapshot import BOOK
from stamps import stamp


def cases():
    return sorted((BOOK / "tests/paths").glob("*.test.mjs"))


def fingerprint():
    # Include the harness, fixture helpers and the unchanged suite runner.
    hasher = sha256(stamp("extra").encode())
    for file in [Path(__file__), *cases()]:
        require(file.resolve() == file, file)
        hasher.update(file.name.encode() + b"\0" + sha256(file.read_bytes()).digest())
    return hasher.hexdigest()


def perform(lab):
    files = cases()
    require(
        files and not (lab / "observation-only").exists(), "Use a clean test area and include all path tests"
    )
    for name in ("logs", "coverage"):
        folder = lab / name
        require(folder.resolve() == folder, folder)
        folder.mkdir(exist_ok=True)
    buf = lab / "logs/paths.log"
    index = lab / "logs/paths.coverage"
    for target in (buf, index):
        require(target.resolve() == target and (not target.exists() or target.stat().st_nlink == 1), target)
    dest = lab / "coverage" / ("paths." + token_hex(8))
    dest.mkdir(mode=0o700)
    index.write_text(dest.name + "\n")
    signature = fingerprint()
    (dest / "source").write_text(signature + "\n")
    env = dict(os.environ)
    for key in (
        "CODEX_RC_TIMELINE_ASSETS",
        "CODEX_RC_ECHO_ASSETS",
        "CODEX_RC_SCREENSHOT_DIR",
        "MENU_SHOT",
        "PLAYWRIGHT_BROWSER_EXECUTABLE",
        "PLAYWRIGHT_CHROMIUM_EXECUTABLE",
        "RC_INVENTORY_OBSERVE",
    ):
        env.pop(key, None)
    env.update(
        RC_INVENTORY_LAB=str(lab),
        RC_INVENTORY_SUITE="paths",
        NODE_OPTIONS="--import=" + (TOOLS / "observe.mjs").as_uri(),
        NODE_V8_COVERAGE=str(dest),
        PLAYWRIGHT_BROWSER="chromium",
    )
    print("Running paths", flush=True)
    with buf.open("w") as f:
        run = subprocess.run(
            ["node", "--test", "--test-concurrency=1", *files],
            cwd=lab / "run",
            stdout=f,
            stderr=subprocess.STDOUT,
            env=env,
        )
        if run.returncode:
            print(buf.read_text()[-1800:])
            run.check_returncode()
        require(signature == fingerprint(), "Supplementary tests changed during the run")
        print("PASS paths", file=f)
    print("PASS paths")
