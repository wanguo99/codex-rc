"""Run the unchanged INT-100 Chromium input and its 022 A assertions against the 023 B dist."""

from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from uuid import UUID, uuid4

from batch import FE, ROOT, git, require
from browser_shutdown import stage
from decision_service_results import load, unique
from import_022_results import exact
from quota_body_023 import sources
from quota_disabled_022_results import browser_cases
from receipt_023 import DOC, ID
from scripts.build.artifacts import manifest
from scripts.build.common import digest
from web_lab import run_browser

INPUT = Path(__file__).with_name("quota_disabled_022_browser.mjs")
FILES = ("tests/workspace/fixture.mjs", "tests/workspace/login.mjs", "package-lock.json")
OUT = DOC / "quota-panel.json"


def inputs(matrix):
    pins, _, target, info = sources(matrix)
    require(
        digest(INPUT) == "a180bd0779591e2c56771fc80c6eb77f4e630058df2b43e256cce2b0bc84d0df", "Different input"
    )
    return target, dict(
        batch=ID,
        group="B",
        engine="chromium",
        backendTested=False,
        pins=pins,
        run=info["run"],
        dist=info["frontendSha256"],
        fixture=digest(INPUT),
        driver=digest(Path(__file__)),
        dependencies={
            p: sha256(git(ROOT, "show", pins[FE] + ":rust-frontend/" + p)).hexdigest() for p in FILES
        },
    )


def run(matrix, folder, browsers):
    target, meta = inputs(matrix)
    require(
        os.geteuid()
        and __debug__
        and sys.prefix != sys.base_prefix
        and folder.resolve() == folder
        and folder.is_relative_to(ROOT / ".local")
        and not folder.is_relative_to(matrix)
        and not folder.parent.stat().st_mode & 0o077,
        "Use a new private output and the lab environment",
    )
    folder.mkdir(mode=0o700)
    with TemporaryDirectory(dir=folder) as tmp:
        web = stage(Path(tmp), target, matrix, meta["pins"]) / "rust-frontend"
        case = web / INPUT.name
        with case.open("xb") as out:
            out.write(INPUT.read_bytes())

        def check():
            exact(digest(case), meta["fixture"])
            exact({p: digest(web / p) for p in FILES}, meta["dependencies"])
            exact(manifest(web / "dist")["sha256"], meta["dist"])

        check()
        code = run_browser(
            web, browsers, folder, "chromium", "panel", ["node", "--no-warnings", case.name]
        ).returncode
        check()
    with (folder / "run.json").open("x") as stream:
        print(
            json.dumps(dict(meta, attempt=uuid4().hex, exit=code, raw=digest(folder / "panel.log"))),
            file=stream,
        )
    return code


def verify(matrix, folder):
    _, meta = inputs(matrix)
    record = load(folder / "run.json")
    log = folder / "panel.log"
    exact(record, dict(meta, attempt=UUID(record["attempt"], version=4).hex, exit=0, raw=digest(log)))
    rows = [json.loads(line, object_pairs_hook=unique) for line in log.read_text().splitlines()]
    return dict(record, cases=browser_cases(rows))


if __name__ == "__main__":
    os.umask(0o077)
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("folder", type=Path)
    cli.add_argument("--read", action="store_true")
    cli.add_argument("--output", type=Path)
    args = cli.parse_args()
    m = args.matrix.resolve(strict=True)
    folder = args.folder.absolute()
    if not args.read:
        code = run(m, folder, (Path.home() / ".cache/ms-playwright").resolve(strict=True))
        if code:
            raise SystemExit(code)
    data = verify(m, folder)
    if args.output:
        with args.output.open("x") as stream:
            print(json.dumps(data, indent=2), file=stream)
    elif args.read:
        exact(load(OUT), data)
    print("023 B Chromium", len(data["cases"]), "inputs verified")
