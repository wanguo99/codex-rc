"""Recompute INT-069/070 results from allowlisted process markers and the actual build receipts."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from batch import INT, ROOT, require
import decision_services as probe
from prepare_matrix import PROFILES
from scripts.build.common import digest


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
        source = folder / f"{group}-{case}"
        raw = (source / f"{group}.out").read_bytes()
        require(sha256(raw).hexdigest() == row["stdout"], "Changed process output")
        require(digest(source / f"{group}.err") == row["stderr"], "Changed process diagnostics")
        row["trace"] = raw.decode("ascii").splitlines()
    return data


def pending(obs):
    """The old held-key fixture permits an HTTP error or a rejected business response."""
    missing, read, reply = obs["missing"], obs["temporary"], obs["reply"]
    error = obs["temporaryCode"]
    require(
        400 <= missing <= 599
        and obs["missingCode"] == f"HTTP_{missing}"
        and 400 <= read <= 599
        and (error == f"HTTP_{read}" or (read == 503 and error == "TARGET_READ_UNAVAILABLE"))
        and 100 <= reply <= 599
        and obs["rejected"] == (reply < 400)
        and obs["native"] == 0,
        "Inconsistent status, code or held-key receipt",
    )
    return [
        f"RC absent {missing} HTTP_{missing}",
        f"RC uncertain {read} {error} {reply} {int(obs['rejected'])} 0",
        f"INT held {read} {reply} 0",
        "RC restored",
    ]


def uploads(rust):
    # The pinned test_rust_project_boundary.py asserts these original outcomes before
    # it can emit the markers. The new INT-070 verdict is computed separately.
    lines = ["RC disk 503 HTTP_503 1"]
    for short, status in [(1, 503), (0, 403)] if rust else [(0, 503)]:
        flags = f"{int(rust)} {short} {status}"
        lines.extend([f"RC upload {flags} HTTP_{status} 1 1", f"INT H101 {flags} 1 1"])
    return [*lines, "RC no-turn"]


def checked_trace(trace, group, case):
    """Rebuild the entire allowed transcript including the independent fixture markers."""
    require(type(trace) is list and all(type(s) is str and s.isascii() for s in trace), "Invalid trace")
    raw = ("\n".join(trace) + "\n").encode("ascii")
    obs = probe.observations(raw, group, case)
    rust = group in "CD"
    expected = []
    if not rust:
        require(
            len(trace) >= 2 and re.fullmatch(r"HTTPS certificate SHA-256: [a-f0-9]{64}", trace[1]),
            "Missing temporary certificate digest",
        )
        expected.extend(["Codex RC configuration is valid.", trace[1]])
    expected.extend(pending(obs) if case == "H091" else uploads(rust))
    message = (
        "pending revisions and two-device receipts" if case == "H091" else "H101 at bound 201 over bound 413"
    )
    passed = f"PASS {'Rust' if rust else 'Python'} {message}"
    # Python releases the pending fixture's server before that test prints its PASS.
    if rust:
        expected.extend([passed, "INT rust"])
    elif case == "H091":
        expected.extend(["INT packaged", passed])
    else:
        expected.extend([passed, "INT packaged"])
    expected.append("PASS: 10 v2 HTTP operations validated against the reference route models")
    require(trace == expected, "Missing, reordered or contradictory service markers")
    return raw, obs


def verify(batch, data):
    pins = probe.fixed(batch)
    _, uid, groups = probe.PINS[batch]
    matrix = load(ROOT / f"docs/acceptance/{batch}/matrix.json")
    require(data.keys() == {"batch", "pins", "attempt", "driver", "rows"}, "Unknown fields")
    require(
        re.fullmatch("[a-f0-9]{32}", data["attempt"]) and matrix["batch"] == data["batch"] == uid, "Batch"
    )
    require(data["pins"] == pins and data["driver"] == digest(Path(probe.__file__)), "Changed source")
    require(
        {branch: info["commit"] for branch, info in matrix["branches"].items()} == pins
        and matrix["framework"]["commit"] == pins[INT]
        and set(matrix["groups"]) == set(groups),
        "Different matrix sources or slots",
    )
    require(len(data["rows"]) == len(groups) * len(probe.CASES), "Missing or extra row")
    verdicts = Counter()
    for i, group in enumerate(groups):
        proof = matrix["groups"][group]
        require(proof["profile"] == PROFILES[group], "Different group profile")
        with TemporaryDirectory() as tmp:
            expected = probe.prepare(Path(tmp) / group, group, pins)
        for j, (case, issue) in enumerate(probe.CASES.items()):
            row = data["rows"][i * len(probe.CASES) + j]
            trace = row["trace"]
            raw, obs = checked_trace(trace, group, case)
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
