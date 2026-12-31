"""Recompute INT-069/070 results from allowlisted process markers and the actual build receipts."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from batch import ROOT, require
import decision_services as probe
from scripts.build.common import digest

# Only synthetic status markers and the ephemeral certificate digest can leave the lab.
LINE = re.compile(
    r"Codex RC configuration is valid\.|HTTPS certificate SHA-256: [a-f0-9]{64}"
    r"|PASS: 10 v2 HTTP operations validated against the reference route models"
    r"|PASS (?:Python|Rust) (?:H101 at bound 201 over bound 413|pending revisions and two-device receipts)"
    r"|RC (?:absent|disk) \d{3} HTTP_\d{3}(?: [01])?"
    r"|RC uncertain \d{3} (?:HTTP_\d{3}|TARGET_READ_UNAVAILABLE) \d{3} [01] \d+"
    r"|RC (?:restored|no-turn)|RC upload [01] [01] \d{3} HTTP_\d{3} [01] [01]"
    r"|INT (?:packaged|rust|held \d{3} \d{3} \d+|H101 [01] [01] \d{3} [01] [01])"
)


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "Repeated field")
    return obj


def load(path):
    return json.loads(path.read_text(), object_pairs_hook=unique)


def collect(folder):
    data = load(folder / "result.json")
    for row in data["rows"]:
        group, case = row["group"], row["case"]
        require(group in list("ABCD") and case in probe.CASES, "Unexpected slot")
        raw = (folder / f"{group}-{case}" / f"{group}.out").read_bytes()
        row["trace"] = raw.decode("ascii").splitlines()
    return data


def verify(batch, data):
    pins = probe.fixed(batch)
    _, uid, groups = probe.PINS[batch]
    matrix = load(ROOT / f"docs/acceptance/{batch}/matrix.json")
    require(data.keys() == {"batch", "pins", "attempt", "driver", "rows"}, "Unknown fields")
    require(
        re.fullmatch("[a-f0-9]{32}", data["attempt"]) and matrix["batch"] == data["batch"] == uid, "Batch"
    )
    require(data["pins"] == pins and data["driver"] == digest(Path(probe.__file__)), "Changed source")
    require(len(data["rows"]) == len(groups) * len(probe.CASES), "Missing or extra row")
    verdicts = Counter()
    for i, group in enumerate(groups):
        proof = matrix["groups"][group]
        with TemporaryDirectory() as tmp:
            expected = probe.prepare(Path(tmp) / group, group, pins)
        for j, (case, issue) in enumerate(probe.CASES.items()):
            row = data["rows"][i * len(probe.CASES) + j]
            trace = row["trace"]
            require(all(LINE.fullmatch(line) for line in trace), "Unreviewed output")
            raw = ("\n".join(trace) + "\n").encode("ascii")
            obs = probe.observations(raw, group, case)
            require(type(row["ms"]) is int and row["ms"] > 0, "Duration")
            state = "passed" if probe.conforms(case, group, obs) else "difference"
            checked = dict(
                issue=issue,
                group=group,
                case=case,
                state=state,
                run=proof["run"],
                binary=proof["binarySha256"],
                web=proof["frontendSha256"],
                fixtures=expected,
                exit=0,
                stdout=sha256(raw).hexdigest(),
                stderr=sha256(b"").hexdigest(),
                observed=obs,
                ms=row["ms"],
                trace=trace,
            )
            require(
                json.dumps(row, sort_keys=True) == json.dumps(checked, sort_keys=True), "Altered evidence"
            )
            verdicts[state] += 1
    return verdicts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", choices=probe.PINS)
    parser.add_argument("--export", type=Path, help="New private run to verify and archive once")
    a = parser.parse_args()
    path = ROOT / f"docs/acceptance/{a.batch}/decision-services.json"
    data = collect(a.export) if a.export else load(path)
    counts = verify(a.batch, data)
    if a.export:
        with path.open("x") as archive:
            print(json.dumps(data, indent=2), file=archive)
    print(a.batch, dict(counts))
    raise SystemExit(int(bool(counts["difference"])))
