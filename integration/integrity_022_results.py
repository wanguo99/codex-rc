"""Independent 022 H054 evidence checks. Keep historical comparisons separate from adopted rules."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from batch import INT, ROOT, require
from candidate_controls import bound
import decision_service_results as common
import integrity_022 as base
import integrity_022_trace as trace
from scripts.build.common import digest
from prepare_matrix import PROFILES

PATH = ROOT / "docs/acceptance/022/integrity.json"
INPUTS = {"": base, "t": trace}


def exact(value, expected):
    require(
        json.dumps(value, sort_keys=True, allow_nan=False) == json.dumps(expected, sort_keys=True),
        "Unexpected 022 observation",
    )


def approved(row, group, probe):
    kind = row["case"]
    if kind == "complete":
        exact(row, base.complete(group))
        return
    expected = probe.expected(kind)
    if row == expected:
        exact(row, expected)
        return
    # Preserve only the observed differences in the evidence format. Do not
    # change the runner's verdict or reinterpret an untrusted view as success.
    require(group in ("A", "B"), "Review different Rust result")
    if probe is base:
        require(kind in ("expired", "blank"), "Review refusal")
        expected.update(
            read=200,
            retry=200,
            readVisible=True,
            retryVisible=True,
            unverified=False,
            unchanged=kind == "blank",
            awaiting=False,
        )
    else:
        require(kind in ("expired", "retry-first", "blank-all"), "Review chronology")
        blank = kind == "blank-all"
        if not blank:
            expected["samples"] = expected["samples"][:2] + [["unknown", False]] * 2
        expected.update(
            unchanged=blank,
            replies=[[200, True, ["confirmed", "confirmed" if blank else "unknown"], False]] * 2,
        )
    exact(row, expected)


def checks(group, case, probe, lines):
    require(
        type(lines) is list and all(type(token) is str and token.isascii() for token in lines),
        "Invalid evidence",
    )
    raw = ("\n".join(lines) + "\n").encode("ascii")
    observed = probe.observations(raw, group, case)
    expected = []
    if group in ("A", "B"):
        require(
            re.fullmatch("HTTPS certificate SHA-256: [a-f0-9]{64}", lines[1]), "Missing test certificate hash"
        )
        expected.extend(["Codex RC configuration is valid.", lines[1]])
    if case == base.STOPPED:
        for result in observed["cases"]:
            facts = {k: v for k, v in result.items() if k in base.legacy.FIELDS}
            expected.append(base.legacy.PREFIX + json.dumps(facts))
        expected.extend(
            ["PASS: 9 v2 HTTP operations validated against the reference route models", base.legacy.FINISHED]
        )
    else:
        for row in observed["rows"]:
            approved(row, group, probe)
            expected.append("INT022 " + json.dumps(row, separators=(",", ":")))
        expected.append("PASS: 7 v2 HTTP operations validated against the reference route models")
    exact(lines, expected)
    state = "passed" if probe.conforms(case, group, observed) else "difference"
    return dict(stdout=sha256(raw).hexdigest(), observed=observed, state=state)


def collect(root):
    return {
        prefix + group: bound(common.collect, probe=probe)(root / (prefix + group))
        for group in "ABCD"
        for prefix, probe in INPUTS.items()
    }


def verify_run(group, probe, run, proof, pins, fixtures):
    exact(proof["profile"], PROFILES[group])
    require(re.fullmatch("[a-f0-9]{32}", run["attempt"]), "Unknown attempt")
    rows = []
    for case, row in zip(probe.CASES, run["rows"], strict=True):
        require(type(row["ms"]) is int and row["ms"] > 0, "Invalid duration")
        rows.append(
            dict(
                issue=probe.CASES[case],
                group=group,
                case=case,
                run=proof["run"],
                binary=proof["binarySha256"],
                web=proof["frontendSha256"],
                fixtures=fixtures,
                stderr=sha256(b"").hexdigest(),
                exit=0,
                ms=row["ms"],
                trace=row["trace"],
                **checks(group, case, probe, row["trace"]),
            )
        )
    exact(
        run,
        dict(
            batch=base.PINS["022"][1],
            pins=pins,
            driver=digest(Path(probe.__file__)),
            attempt=run["attempt"],
            rows=rows,
        ),
    )
    return Counter(r["state"] for r in rows)


def verify(data):
    pins = base.fixed("022")
    public = common.load(PATH.with_name("matrix.json"))
    exact(public["batch"], base.PINS["022"][1])
    exact(public["framework"]["commit"], pins[INT])
    exact(sorted(public["groups"]), list("ABCD"))
    exact({branch: ref["commit"] for branch, ref in public["branches"].items()}, pins)
    exact(sorted(data), sorted(prefix + g for g in "ABCD" for prefix in INPUTS))
    require(len({k["attempt"] for k in data.values()}) == len(data), "Reused run")
    counts = Counter()
    for prefix, probe in INPUTS.items():
        with TemporaryDirectory(dir=ROOT / ".local") as directory:
            fixtures = probe.prepare(Path(directory) / "src", "A", pins)
        for group in "ABCD":
            counts.update(
                verify_run(group, probe, data[prefix + group], public["groups"][group], pins, fixtures)
            )
    return counts


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--export", type=Path)
    a = cli.parse_args()
    data = collect(a.export) if a.export else common.load(PATH)
    counts = verify(data)
    if a.export:
        with PATH.open("x") as stream:
            print(json.dumps(data, indent=2), file=stream)
    print(dict(counts))
    raise SystemExit(int(bool(counts["difference"])))
