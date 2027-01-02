"""019 INT-086. Duplicate H101 at the packaged service boundary on synthetic SFTP."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil

from batch import ROOT, require
from candidate_controls import bound
from decision_service_results import unique
import decision_services as service
from scripts.build.common import digest
from timing_review import change

PINS = {"019": (*service.PINS["019"][:2], "AC")}
CASES = {"decision_086_probe": "INT-086"}
JOBS = ("sequence", "overlap", "lost")
SIZE = 131072
PAYLOAD = sha256(b"B" * SIZE).hexdigest()


def prepare(folder, group, pins):
    expected = service.prepare(folder, group, pins)
    adapter = folder / "decision_086_adapter.py"
    adapter.write_text(
        change((folder / "H101.py").read_text(), "project.CAP == 4096", "project.CAP == 131072")
    )
    probe = folder / "decision_086_probe.py"
    shutil.copyfile(Path(__file__).with_name(probe.name), probe)
    return expected | {f.name: digest(f) for f in (probe, adapter, Path(service.__file__))}


def observations(raw, group, case):
    text = raw.decode("ascii")
    require(group in ("A", "C") and case in CASES, "Unexpected group")
    require(
        re.findall(r"^INT (packaged|rust)$", text, re.M) == ["packaged" if group == "A" else "rust"],
        "Service",
    )
    counts = re.findall(
        r"^PASS: (\d+) v2 HTTP operations validated against the reference route models$", text, re.M
    )
    require(len(counts) == 1 and int(counts[0]) > 0, "Missing route validation")
    rows = [
        json.loads(line[7:], object_pairs_hook=unique)
        for line in text.splitlines()
        if line.startswith("INT086 ")
    ]
    require([r["kind"] for r in rows] == list(JOBS), "Missing checks")
    return dict(routes=int(counts[0]), rows=rows)


def expected(kind, writes):
    require(kind in JOBS and writes, "Unseen transfer")
    total = 0
    for offset, length, accepted in writes:
        require(all(type(n) is int for n in (offset, length, accepted)), "Write type")
        require(offset == total and length == accepted > 0, "Repeated, incomplete or missing write")
        total += accepted
    require(total == SIZE, "Wrong upload size")
    busy = kind == "overlap"
    lost = kind == "lost"
    code = 429 if busy else 409
    final = [1, len(writes), 1, 1, 0, 1]
    checkpoint = [1, 1, 0, 1, 1, 0] if busy else final
    return dict(
        kind=kind,
        sameRequest=True,
        first=0 if lost else 201,
        dropAfterRename=lost,
        retry=code,
        code="HTTP_" + str(code),
        before=checkpoint,
        after=checkpoint,
        final=final,
        writes=writes,
        originalFiles=True,
        sameFile=True,
        size=SIZE,
        contentSha256=PAYLOAD,
        operations=0,
        start=0,
        steer=0,
    )


def conforms(case, group, record):
    require(case in CASES and group in ("A", "C"), "Wrong result")
    try:
        expected_rows = [expected(k, row["writes"]) for k, row in zip(JOBS, record["rows"], strict=True)]
    except ValueError:
        return False
    return json.dumps(expected_rows, sort_keys=True) == json.dumps(record["rows"], sort_keys=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    a = parser.parse_args()
    directory = Path(os.environ["TMPDIR"]).resolve(strict=True)
    require(
        directory.is_relative_to(ROOT / ".local") and not directory.stat().st_mode & 0o077, "Private TMPDIR"
    )
    run = bound(
        service.run,
        PINS=PINS,
        CASES=CASES,
        prepare=prepare,
        observations=observations,
        conforms=conforms,
        __file__=__file__,
    )
    raise SystemExit(run("019", a.matrix.resolve(strict=True), a.output.absolute()))
