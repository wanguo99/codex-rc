"""023 B: run the pinned 18 H064 transport and identity controls in an isolated Node process."""

from argparse import ArgumentParser
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from batch import ROOT, require
from browser_shutdown import stage
from candidate_controls import bound
from evidence import checked_group, context
from priority_018_web import outcome
import receipt_023 as receipt
from scripts.build.common import digest
from web_lab import run_browser

FILE = "tests/fe13/quota-navigation.test.mjs"
SHA = "d2000a68345a58787b0017394a0fcd2771f06bc2cac229701d19f73aa61c8450"
TITLES = (
    [
        "W20-057/059/064–067 · interrupted H064 body with " + reason
        for reason in (
            "body",
            "disconnected",
            "explicit",
            "same device rebound",
            "epoch retired",
            "401",
            "403",
        )
    ]
    + [
        f"INT-060 · H064 late body {late} after {reason}"
        for reason in ("cancel", "device", "account", "epoch", "disconnect")
        for late in ("success", "failure")
    ]
    + ["INT-060 · loss before headers and WSS disconnect keep the original H064 start time"]
)


def observations(text, code):
    require(type(code) is int and code in (0, 1), "Invalid exit")
    require(text.splitlines().count("1..18") == 1, "Wrong plan")
    return bound(outcome, SUITES={"quota": TITLES})("quota", text, code)


def main(matrix, folder, read, export):
    pins = receipt.fixed("023")
    target, proof = checked_group(matrix, context(matrix, pins), "B")
    public = receipt.reader.load(receipt.DOC / "matrix.json")
    require(public["batch"] == receipt.ID and proof == public["groups"]["B"], "Wrong B")
    require(
        folder == folder.resolve()
        and folder.is_relative_to(ROOT / ".local")
        and not folder.is_relative_to(matrix),
        "Private output",
    )
    meta = folder / "run.json"
    identity = dict(
        group="B", run=proof["run"], batch=receipt.ID, fixture=SHA, runner=digest(Path(__file__)), pins=pins
    )
    if not read:
        folder.mkdir(mode=0o700)
        with TemporaryDirectory(dir=folder) as tmp:
            src = stage(Path(tmp), target, matrix, pins)
            script = src / "rust-frontend" / FILE
            require(digest(script) == SHA, "Changed source controls")
            command = ["node", "--test", "--test-concurrency=1", "--test-reporter=tap", str(script)]
            code = run_browser(
                src,
                (Path.home() / ".cache/ms-playwright").resolve(strict=True),
                folder,
                "chromium",
                "source",
                command,
            ).returncode
            with meta.open("x") as out:
                print(json.dumps(dict(identity, attempt=uuid4().hex, exit=code)), file=out)
    record = receipt.reader.load(meta)
    require(
        record == dict(identity, attempt=record["attempt"], exit=record["exit"])
        and len(record["attempt"]) == 32,
        "Unexpected provenance",
    )
    log = folder / "source.log"
    totals = observations(log.read_text(), record["exit"])
    data = dict(record, totals=totals, log=digest(log), tests=TITLES)
    if read:
        receipt.output(receipt.DOC / "quota-source.json", data, export)
    print(totals)
    return record["exit"]


if __name__ == "__main__":
    os.umask(0o077)
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("folder", type=Path)
    cli.add_argument("--read", action="store_true")
    cli.add_argument("--export", action="store_true")
    args = cli.parse_args()
    require(args.read or not args.export, "Read before export")
    raise SystemExit(main(args.matrix.resolve(strict=True), args.folder.absolute(), args.read, args.export))
