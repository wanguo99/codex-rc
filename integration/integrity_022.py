"""022 INT-042. Verify admitted operations and the original five stopped copies separately."""

import argparse
import json
import os
from pathlib import Path
import re
import shutil

from batch import BE, ROOT, ancestor, git, read_pins, require
import batch_integrity as legacy
from candidate_controls import bound
import decision_services as service
from scripts.build.common import digest
from service_018_contrast import BATCH, archive_ok
from timing_review import change

FIX = "6c898d7eb8110d8a4ca76b97eb8dab8ab74e6770"
PINS = {
    "022": (
        "4935aaef69753f56d83ac39f60a677416507d4cb456d2463abcd7afee4640117",
        "2b450a0e0c374e45ac153ccc2fc7f278",
        "ABCD",
    )
}
P3 = "2f62ee5dc5222aad1f80a4e6b241390b61333f4169a00987c9c698d33dafc885"
ACTIVE = "integrity_022_probe"
STOPPED = "batch_integrity_probe"
CASES = {ACTIVE: "INT-042", STOPPED: "INT-042"}
JOBS = ("peer", "null", "operation-blob", "batch-blob", "awaiting", "expired", "blank")


def fixed(batch):
    path = ROOT / "integration/batches/022.json"
    require(batch == "022" and digest(path) == PINS[batch][0], "Expected 022 pins")
    pins = read_pins(path)
    ancestor(FIX, pins[BE])
    files = ["rust/src/operations/" + name for name in ("batch.rs", "recovery.rs", "recovery/tests.rs")]
    require(
        not git(ROOT, "diff", "--name-only", FIX, pins[BE], "--", *files, "scripts/test_rust_p3_writes.py"),
        "Review follow-up",
    )
    return pins


def prepare(src, group, pins):
    legacy.prepare(pins, src)
    original = src / "scripts/test_rust_p3_writes.py"
    cases = src / "integrity_022_cases.py"
    extra = src / (ACTIVE + ".py")
    require(digest(original) == P3 and digest(src / legacy.PROBE) == BATCH, "Changed P3 or restart fixture")
    anchor = "    if rust:\n        await damaged_batches(t, peer, body, url, result)"
    script = change(original.read_text(), anchor, "    await observe(t, peer, body, url, result)\n" + anchor)
    compile(script, cases.name, "exec")
    cases.write_text(script)
    shutil.copyfile(Path(__file__).with_name(extra.name), extra)
    return {
        **legacy.HELPERS,
        legacy.PROBE: BATCH,
        original.name: P3,
        "test_rust_p0_routes.py": legacy.FIXTURE,
        **{p.name: digest(p) for p in (cases, extra, Path(legacy.__file__), Path(service.__file__))},
    }


def expected(kind):
    require(kind in JOBS, "Unknown damage")
    return dict(
        case=kind,
        read=404,
        readVisible=False,
        retry=404,
        retryVisible=False,
        unverified=True,
        unchanged=True,
        awaiting=kind in ("awaiting", "expired"),
        restored=True,
        archive=2,
        unarchive=1,
    )


def complete(group):
    return dict(
        case="complete", group=group, archive=2, unarchive=1, responses=0, starts=0, extra=group in "CD"
    )


def observations(raw, group, case):
    if case == STOPPED:
        result = legacy.parse(group, 0, raw)
        result["matchesDecision"] = archive_ok(result)
        return result
    require(case == ACTIVE and group in tuple("ABCD"), "Unknown group")
    text = raw.decode("ascii")
    counts = re.findall(
        r"^PASS: (\d+) v2 HTTP operations validated against the reference route models$", text, re.M
    )
    require(len(counts) == 1 and int(counts[0]) > 0, "Route checks missing")
    rows = [
        json.loads(s[7:], object_pairs_hook=legacy.fields)
        for s in text.splitlines()
        if s.startswith("INT022 ")
    ]
    require([row["case"] for row in rows] == [*JOBS, "complete"], "Missing observation")
    return dict(routes=int(counts[0]), rows=rows)


def conforms(case, group, record):
    if case == STOPPED:
        return record["matchesDecision"]
    require(case == ACTIVE, "Unexpected test")
    expected_rows = [expected(k) for k in JOBS] + [complete(group)]
    return json.dumps(record["rows"], sort_keys=True) == json.dumps(expected_rows, sort_keys=True)


def run(matrix, output, groups, cases):
    directory = Path(os.environ["TMPDIR"]).resolve(strict=True)
    require(
        directory.is_relative_to(ROOT / ".local") and not directory.stat().st_mode & 0o077,
        "Use private TMPDIR",
    )
    require(len(groups) == len(set(groups)) and len(cases) == len(set(cases)), "Duplicate steps")
    invoke = bound(
        service.run,
        PINS={"022": (*PINS["022"][:2], groups)},
        CASES={k: CASES[k] for k in cases},
        prepare=prepare,
        fixed=fixed,
        observations=observations,
        conforms=conforms,
        __file__=__file__,
    )
    return invoke("022", matrix.resolve(strict=True), output.absolute())


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--groups", nargs="+", choices=tuple("ABCD"), default=tuple("ABCD"))
    cli.add_argument("--cases", nargs="+", choices=CASES, default=tuple(CASES))
    args = cli.parse_args()
    raise SystemExit(run(args.matrix, args.output, args.groups, args.cases))
