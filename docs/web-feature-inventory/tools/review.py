"""Independent review cases. Publish a source stamp only for a finished run."""

from hashlib import sha256
import os
from pathlib import Path
import subprocess
import tempfile

from contracts import TOOLS, require
from snapshot import BOOK
from stamps import stamp


def cases():
    return sorted((BOOK / "tests/review").glob("*.test.mjs"))


def fingerprint():
    hasher = sha256(stamp("extra").encode())
    for file in [Path(__file__), *cases()]:
        require(file.resolve() == file, file)
        hasher.update(file.name.encode() + b"\0" + sha256(file.read_bytes()).digest())
    return hasher.hexdigest()


def perform(lab):
    files = cases()
    require(files and not (lab / "observation-only").exists(), "Use the original build for review")
    for path in (lab / "coverage", lab / "logs"):
        require(path.resolve() == path, path)
        path.mkdir(exist_ok=True)
    work = Path(tempfile.mkdtemp(dir=lab / "coverage", prefix="review."))
    # Invalidate the old pointer immediately, including when an interrupted attempt leaves no summary.
    log = lab / "logs/review.log"
    index = lab / "logs/review.coverage"
    for file in (log, index):
        require(file.resolve() == file and (not file.exists() or file.stat().st_nlink == 1), file)
    index.write_text(work.name + "\n")
    env = {
        k: v
        for k, v in os.environ.items()
        if k
        not in {
            "CODEX_RC_TIMELINE_ASSETS",
            "CODEX_RC_ECHO_ASSETS",
            "CODEX_RC_SCREENSHOT_DIR",
            "MENU_SHOT",
            "PLAYWRIGHT_BROWSER_EXECUTABLE",
            "PLAYWRIGHT_CHROMIUM_EXECUTABLE",
            "RC_INVENTORY_OBSERVE",
        }
    }
    env.update(
        RC_INVENTORY_LAB=str(lab),
        RC_INVENTORY_SUITE="review",
        NODE_OPTIONS="--import=" + (TOOLS / "observe.mjs").as_uri(),
        NODE_V8_COVERAGE=str(work),
        PLAYWRIGHT_BROWSER="chromium",
    )
    digest = fingerprint()
    print("Running review", flush=True)
    with log.open("w") as trace:
        run = subprocess.run(
            ["node", "--test", "--test-concurrency=1", *files],
            cwd=lab / "run",
            stdout=trace,
            stderr=subprocess.STDOUT,
            env=env,
        )
        if run.returncode:
            print(log.read_text()[-1800:])
            run.check_returncode()
        require(digest == fingerprint(), "Review inputs changed")
        (work / "source").write_text(digest + "\n")
        print("PASS review", file=trace)
    print("PASS review")
