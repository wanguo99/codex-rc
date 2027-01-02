"""IT501. Run original I113/I114 tests and isolated controls on the verified 023 B Web bundle."""

from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4

from batch import FE, ROOT, git, require
from browser_shutdown import stage
from import_022_results import exact
from quota_body_023 import sources
from receipt_023 import ID
from scripts.build.artifacts import manifest
from scripts.build.common import digest
from web_lab import run_browser

ENGINES = ("chromium", "firefox", "webkit")
EXTRA = Path(__file__).with_suffix(".mjs")
ORIGINAL = ("tests/fe13/plan-views.test.mjs", "tests/fe13/update-workspace.test.mjs")
FILES = (
    *ORIGINAL,
    "package-lock.json",
    "tests/fe13/update-fixture.mjs",
    "tests/workspace/fixture.mjs",
    "tests/workspace/login.mjs",
    "tests/tasks/review/workspace.mjs",
    "tests/fixture-browser.mjs",
    "src/features/tasks/PlanWindow.vue",
    "src/features/settings/UpdatePolicy.vue",
    "src/features/settings/useServiceUpdates.ts",
)
SUITES = {
    "original": [
        "FE13-I113 W19-491/495/499/503 only the focused plan consumes keyboard resizing",
        "W24-616 W24-617 W24-631 W24-633..645 W24-648..651 W24-780 W24-781 consent and conflict",
        "FE13-I114 W24-781 a rejected resubmission replaces both success and cached check feedback",
    ],
    "control": [
        "FE13-I113 child controls and keyboard limits",
        "FE13-I114 recheck after refusal and confirmation of a replacement revision",
    ],
}


def command(suite):
    paths = ORIGINAL if suite == "original" else [EXTRA.name]
    pattern = "^(?:" + "|".join(map(re.escape, SUITES[suite])) + ")$"
    return [
        "node",
        "--test",
        "--test-reporter=tap",
        "--test-concurrency=1",
        "--test-name-pattern=" + pattern,
        *paths,
    ]


def inputs(matrix):
    pins, _, target, proof = sources(matrix)
    return target, dict(
        batch=ID,
        group="B",
        pins=pins,
        run=proof["run"],
        dist=proof["frontendSha256"],
        backendTested=False,
        files={
            name: sha256(git(ROOT, "show", pins[FE] + ":rust-frontend/" + name)).hexdigest() for name in FILES
        },
        fixture=digest(EXTRA),
        runner=digest(Path(__file__)),
    )


def run(matrix, folder, browsers):
    require(
        os.geteuid()
        and __debug__
        and sys.prefix != sys.base_prefix
        and folder.resolve() == folder
        and folder.is_relative_to(ROOT / ".local")
        and not folder.is_relative_to(matrix)
        and folder.parent.stat().st_uid == os.geteuid()
        and not folder.parent.stat().st_mode & 0o077,
        "Use a private output and a venv",
    )
    target, meta = inputs(matrix)
    folder.mkdir(mode=0o700)
    rows = {}

    def save():
        temp = folder / "journal.tmp"
        temp.write_text(json.dumps(dict(meta, rows=rows), sort_keys=True) + "\n")
        temp.replace(folder / "run.json")

    for engine in ENGINES:
        for suite in SUITES:
            rows[engine + "-" + suite] = dict(
                engine=engine, suite=suite, state="not-run", attempt=uuid4().hex
            )
    save()
    with TemporaryDirectory(dir=folder) as tmp:
        web = stage(Path(tmp), target, matrix, meta["pins"]) / "rust-frontend"
        with (web / EXTRA.name).open("xb") as stream:
            stream.write(EXTRA.read_bytes())

        def check():
            exact({p: digest(web / p) for p in FILES}, meta["files"])
            exact(digest(web / EXTRA.name), meta["fixture"])
            exact(manifest(web / "dist")["sha256"], meta["dist"])

        check()
        for key, row in rows.items():
            row.update(state="running")
            save()
            code = run_browser(web, browsers, folder, row["engine"], key, command(row["suite"])).returncode
            check()
            row.update(state="failed" if code else "finished", exit=code, log=digest(folder / (key + ".log")))
            save()
            print(key, code, flush=True)
    return int(any(r["exit"] for r in rows.values()))


if __name__ == "__main__":
    os.umask(0o077)
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    raise SystemExit(
        run(
            args.matrix.resolve(strict=True),
            args.output.absolute(),
            (Path.home() / ".cache/ms-playwright").resolve(strict=True),
        )
    )
