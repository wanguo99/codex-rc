"""INT-100. Separate the two clearScope callbacks from actual H027 starts and workspace disposal."""

from argparse import ArgumentParser
from hashlib import sha256
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from batch import require
from candidate_controls import bound
import quota_disabled_023_session as original
from scripts.build.common import digest

PATH = "rust-frontend/tests/fe13/quota_disabled_023_phase.mjs"
COMMAND = [*original.COMMAND[:-1], PATH]
PREVIOUS = "5940bbea316c68177de085a73247476410c07efdaf73a7c0bea50f19edf0a953"


def fixture():
    require(digest(original.FIXTURE) == PREVIOUS, "Changed original simultaneous 401 test")
    text = original.FIXTURE.read_text()
    for before, after in (
        ("clears: 0,", "clears: [], phases: [],"),
        ("row.clears++", "row.clears.push(now())"),
        (
            "    row.cancelled = requests[1].signal.aborted",
            """    function snapshot() {
      row.phases.push([now(), session.authSession.phase.value, session.auth.value?.authenticated ?? null,
        row.identity.length, row.releases, row.clears.length])
    }
    snapshot()
    row.cancelled = requests[1].signal.aborted""",
        ),
        (
            "    t.mock.timers.tick(100)\n    current.finish",
            "    snapshot()\n    t.mock.timers.tick(100)\n    current.finish",
        ),
        ("    row.signedOut = session.auth.value", "    snapshot()\n    row.signedOut = session.auth.value"),
        (
            "    assert.equal(row.clears, 1)",
            """    assert.deepEqual(row.clears, [100, 300])
    assert.deepEqual(row.phases, [
      [100, 'restoring', null, 2, 1, 1],
      [200, 'restoring', null, 2, 1, 1],
      [300, 'signed-out', false, 2, 1, 2],
    ])""",
        ),
    ):
        require(text.count(before) == 1, "Changed session probe")
        text = text.replace(before, after)
    return text.encode()


def source(matrix, folder):
    pins, target, info = original.source(matrix, folder)
    return (
        pins,
        target,
        dict(
            info,
            previous=PREVIOUS,
            runner=digest(Path(__file__)),
            fixture=sha256(fixture()).hexdigest(),
            command=COMMAND,
        ),
    )


def run(matrix, folder):
    source(matrix, folder)
    with TemporaryDirectory(dir=folder.parent) as folder_name:
        probe = Path(folder_name) / Path(PATH).name
        probe.write_bytes(fixture())
        verify = bound(original.verify, FIXTURE=probe, PATH=PATH)
        invoke = bound(original.run, source=source, verify=verify, FIXTURE=probe, PATH=PATH, COMMAND=COMMAND)
        return invoke(matrix, folder)


if __name__ == "__main__":
    os.umask(0o077)
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("folder", type=Path)
    args = cli.parse_args()
    raise SystemExit(run(args.matrix.resolve(strict=True), args.folder.absolute()))
