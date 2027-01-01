"""Run INT-060 source controls on a pristine, verified 023 B front end without opening a browser."""

from argparse import ArgumentParser
from hashlib import sha1
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4

from batch import FE, ROOT, git, require
from browser_shutdown import stage
from evidence import checked_group, context
from prepare_matrix import tracked
import receipt_023 as receipt
from scripts.build.common import digest
from web_lab import run_browser

SOURCE = "f37e089507e249f5744df10a104b04c001972ad5"
FIXTURE = Path(__file__).with_suffix(".mjs")
PATH = "rust-frontend/tests/fe13/quota_retry_023.mjs"
COMMAND = ["node", "--test", "--test-concurrency=1", "--test-reporter=tap", PATH]


def source(matrix, folder):
    pins = receipt.fixed("023")
    require(pins[FE] == SOURCE, "Not the 023 FE")
    target, proof = checked_group(matrix, context(matrix, pins), "B")
    public = receipt.reader.load(receipt.DOC / "matrix.json")
    require(public["batch"] == receipt.ID and public["groups"]["B"] == proof, "Different B")
    require(
        folder == folder.resolve()
        and folder.is_relative_to(ROOT / ".local")
        and not any(folder.is_relative_to(path) for path in (matrix, Path(sys.prefix)))
        and folder.parent.stat().st_uid == os.geteuid()
        and not folder.parent.stat().st_mode & 0o077,
        "Private output",
    )
    info = dict(
        batch=receipt.ID,
        pins=pins,
        group="B",
        run=proof["run"],
        web=proof["frontendSha256"],
        runner=digest(Path(__file__)),
        fixture=digest(FIXTURE),
        command=COMMAND,
        tree=git(ROOT, "rev-parse", SOURCE + ":rust-frontend/src").decode().strip(),
    )
    return pins, target, info


def verify(src):
    tree = "rust-frontend/src"
    expected = dict(
        tracked(ROOT, SOURCE, tree, "rust-frontend/package.json", "rust-frontend/package-lock.json")
    )
    paths = [
        *(src / tree).rglob("*"),
        src / "rust-frontend/package.json",
        src / "rust-frontend/package-lock.json",
    ]
    actual = {}
    for path in paths:
        require(path.resolve() == path, "Changed path")
        if path.is_file():
            data = path.read_bytes()
            actual[path.relative_to(src).as_posix()] = (
                sha1(f"blob {len(data)}\0".encode() + data).hexdigest(),
                bool(path.stat().st_mode & 0o100),
            )
    require(actual == expected and digest(src / PATH) == digest(FIXTURE), "Different source or test")


def run(matrix, folder):
    require(os.geteuid() and __debug__ and sys.prefix != sys.base_prefix, "Use lab venv")
    pins, target, info = source(matrix, folder)
    folder.mkdir(mode=0o700)
    with TemporaryDirectory(dir=folder) as tmp:
        src = stage(Path(tmp), target, matrix, pins)
        require(not (src / PATH).exists(), "Unexpected existing case")
        shutil.copyfile(FIXTURE, src / PATH)
        verify(src)
        empty = folder / "empty"
        empty.mkdir(mode=0o700)
        node = (
            subprocess.check_output(["/usr/bin/node", "--version"], env=dict(PATH="/usr/bin:/bin"))
            .decode()
            .strip()
        )
        info.update(attempt=uuid4().hex, node=node)
        with (folder / "plan.json").open("x") as out:
            print(json.dumps(info), file=out)
        code = run_browser(src, empty, folder, "chromium", "source", COMMAND).returncode
        verify(src)
        with (folder / "run.json").open("x") as out:
            print(json.dumps(dict(info, exit=code, log=digest(folder / "source.log"))), file=out)
        return code


if __name__ == "__main__":
    os.umask(0o077)
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    raise SystemExit(run(args.matrix.resolve(strict=True), args.folder.absolute()))
