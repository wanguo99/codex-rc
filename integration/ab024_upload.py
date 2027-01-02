"""024 INT-054/055. Verify the second item's real directory checks on each packaged Web."""

from functools import partial
from pathlib import Path
from types import SimpleNamespace
import os

from ab024_services import BATCH, LOCK, PINS
from batch import ROOT, read_pins, require
from candidate_controls import bound
from evidence import checked_group, context
import replay
from replay_trace import HELD_024, REGISTRY_024
from rollup import tls_files
from scripts.build.common import digest
import upload_018_paths as paths
import upload_request_origin as origin
import upload_request_origin_results as receipts

# Exact spans of readInteractions, readProjectDirectory and readCommandControl.
# The 023 collector uses 1-based Chromium UTF-16 columns on the second bundle line.
PROFILES = {
    "A": (
        "RcApp-BGnB83er.js",
        "6a6f9ab9aa31dd3bee2702d5231b78aa1c2db8d47ba8133601f65684a61d65ff",
        [(21814, 22508), (23298, 23434), (23692, 24040)],
    ),
    "B": (
        "RcApp-Cuz6bR8r.js",
        "dc25f977f432631643fed9525bb33fdd7fff10ac1c793a8e69e40738bb4d64a2",
        [(34619, 34956), (35736, 35853), (36984, 37264)],
    ),
}
# Chromium async H086 frames identify the caller's await. H067 starts synchronously.
FRAMES = {
    "A": {("directory", "H086"): 23372, ("command", "H086"): 23735, ("command", "H067"): 23787},
    "B": {("directory", "H086"): 35801, ("command", "H086"): 37020, ("command", "H067"): 37047},
}


def fixed(path):
    require(path.resolve(strict=True) == PINS and digest(PINS) == LOCK, "Wrong 024 pins")
    return read_pins(PINS)


def stage(*args):
    src = paths.stage(*args)
    folder = src / paths.SCRIPT
    require(
        digest(folder / "registry_fixture.mjs") == REGISTRY_024
        and digest(folder / "held_response.mjs") == HELD_024,
        "Review Web login helper",
    )
    return src


def build(group):
    role = bound(origin.role, PROFILES=PROFILES)
    fixtures = partial(bound(origin.fixtures, PROFILES=PROFILES), group, True)
    observations = bound(origin.observations, role=role)
    readout = bound(paths.readout, observations=observations, matches=origin.matches, BATCH=BATCH)
    trace = bound(receipts.verify_trace, observer=SimpleNamespace(role=role), FRAMES=FRAMES)
    return SimpleNamespace(__file__=__file__, fixtures=fixtures, readout=readout, trace=trace)


def source(matrix, pins, group):
    frame = context(matrix, fixed(pins))
    require(frame[0]["batch"] == BATCH, "Unexpected 024 batch")
    target, proof = checked_group(matrix, frame, group)
    asset, sha, _ = PROFILES[group]
    dist = target / "frontend/dist"
    require(digest(dist / "assets" / asset) == sha, "Unknown request origin")
    return proof, tls_files(dist)


def read(folder, group, driver, proof, served):
    begin = bound(receipts.begin, paths=SimpleNamespace(BATCH=BATCH))
    run = begin(folder, proof, driver, digest(Path(__file__)), group)
    receipts.exact(run["inputs"], receipts.inputs(group), "Changed order or scope")
    rows = list(receipts.ledger(folder, run, proof, served, driver, group))
    require(len(rows) == len(origin.CASES), "Incomplete upload run")
    for row in rows:
        if row["basePassed"]:
            page = row["client"]
            actual = [r.get("status") for r in page["requests"] if r["kind"] == "H101"]
            receipts.exact(actual, page["statuses"], "Changed XHR receipts")
            require(page["attempts"] == len(actual), "Changed dispatch count")
            require(driver.trace(page, group) == "directory", "Held unrelated response")
        print(group, row["case"], row["state"], row["logSha256"])
    print(run["attempt"], digest(folder / "run.json"))
    return int(any(not row["passed"] for row in rows))


def run(args):
    folder = args.output.absolute()
    require(
        folder == folder.resolve()
        and folder.is_relative_to(ROOT / ".local")
        and folder.parent.stat().st_uid == os.geteuid()
        and not folder.parent.stat().st_mode & 0o077
        and Path(os.environ["TMPDIR"]).resolve(strict=True) == folder.parent,
        "Use a private workspace",
    )
    proof, served = source(args.matrix.resolve(strict=True), args.pins, args.group)
    driver = build(args.group)
    if args.read:
        return read(folder, args.group, driver, proof, served)
    args.cases = origin.CASES
    args.engine = "chromium"
    args.view = "desktop"
    launch = bound(
        paths.run,
        fixed=fixed,
        BATCH=BATCH,
        fixtures=driver.fixtures,
        readout=driver.readout,
        stage=stage,
        __file__=__file__,
    )
    status = launch(args)
    require(status == read(folder, args.group, driver, proof, served), "Mismatched upload verdict")
    return status


if __name__ == "__main__":
    cli = replay.parser(__doc__)
    cli.add_argument("group", choices=tuple(PROFILES))
    cli.add_argument("--read", action="store_true")
    with replay.interruptible():
        raise SystemExit(run(cli.parse_args()))
