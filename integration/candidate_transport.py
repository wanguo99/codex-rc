"""Reproduce missing H101 bodies and, only after evidence, relay the original File for 010."""

import argparse
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

from batch import ROOT, require
from candidate_controls import NUMBER, bound, fixed
from candidate_series import CANDIDATES
from candidate_transitions import binding
from scripts.build.common import digest
import transition_review as review
import upload_transport as lab
import upload_transport_results as results

PUBLIC = ROOT / "docs/acceptance" / NUMBER / "transitions"
VALIDATOR = "fd43de24b84abae10bef995ab269d7e5d6c76ac9457fece99fa2d0bb2586c928"


def candidate(schema):
    # The original reader requests the 007 schema. Only the 010 matrix supplies data.
    require(
        schema == "007" and digest(PUBLIC.parent / "matrix.json") == CANDIDATES[NUMBER][1],
        "Unexpected schema or matrix",
    )
    require(
        digest(Path(results.__file__)) == VALIDATOR and digest(Path(lab.__file__)) == results.OBSERVER,
        "Changed transport lab",
    )
    return fixed(NUMBER)


def instruments():
    transitions = SimpleNamespace(**(vars(review) | dict(binding=binding)))
    source = bound(lab.source, reviewed=candidate, review=transitions, PUBLIC=PUBLIC)
    run_lab = SimpleNamespace(**(vars(lab) | dict(reviewed=candidate, source=source, PUBLIC=PUBLIC)))
    return source, run_lab


def sources():
    _, runtime = instruments()
    info = bound(results.sources, lab=runtime)()
    require(info["number"] == "007" and info["batch"] == CANDIDATES[NUMBER][0], "Mixed transition receipts")
    return info | dict(number=NUMBER, adapter=digest(Path(__file__)))


def readers():
    _, runtime = instruments()
    collect = bound(results.collect, lab=runtime)
    verify = bound(results.require_missing_buffers, collect=collect)
    validate = bound(results.validate, sources=sources)
    return verify, bound(
        results.run, require_missing_buffers=verify, collect=collect, sources=sources, validate=validate
    )


def isolated(args):
    require(os.geteuid() and sys.prefix != sys.base_prefix and __debug__, "Private venv only")
    root = args.matrix.resolve(strict=True)
    browsers = args.browsers.resolve(strict=True)
    folder = args.folder.absolute()
    require(
        folder == folder.resolve()
        and not any(folder.is_relative_to(k) for k in (ROOT, root, browsers, Path(sys.prefix)))
        and folder.parent.stat().st_uid == os.geteuid()
        and not folder.parent.stat().st_mode & 0o077,
        "New private output only",
    )
    sources()
    if args.relay:
        readers()[0](root, args.relay.resolve(strict=True))
    folder.mkdir(mode=0o700)
    cmd = ["bwrap", "--die-with-parent", "--unshare-net", "--unshare-pid"]
    for path in ("/bin", "/usr", "/lib", "/lib64", "/etc", ROOT, root, browsers, Path(sys.prefix)):
        cmd.extend(["--ro-bind", path, path])
    cmd += [
        "--tmpfs",
        "/etc/ssh",
        "--tmpfs",
        "/tmp",
        "--proc",
        "/proc",
        "--dev",
        "/dev",
        "--bind",
        folder,
        folder,
        "--chdir",
        ROOT,
        "--",
        sys.executable,
        "-EsB",
        "-c",
        "import sys; sys.path.insert(0,'integration'); from candidate_transport import main; sys.exit(main(True))",
        "run",
        root,
        folder,
        "--browsers",
        browsers,
    ]
    if args.relay:
        cmd += ["--relay", folder]
    return subprocess.run(
        cmd,
        env=dict(PATH="/usr/bin:/bin", HOME="/tmp", TMPDIR="/tmp", LANG="C.UTF-8"),
        stdin=subprocess.DEVNULL,
    ).returncode


def main(inner=False):
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    action = p.add_subparsers(dest="action", required=True)
    run = action.add_parser("run", allow_abbrev=False)
    run.add_argument("matrix", type=Path)
    run.add_argument("folder", type=Path)
    run.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    run.add_argument("--relay", type=Path)
    archive = action.add_parser("archive", allow_abbrev=False)
    for k in ("matrix", "original", "relay", "output"):
        archive.add_argument(k, type=Path)
    a = p.parse_args()
    if a.action == "archive":
        return readers()[1](a)
    if inner:
        return bound(lab.worker, source=instruments()[0])(a)
    return isolated(a)


if __name__ == "__main__":
    sys.exit(main())
