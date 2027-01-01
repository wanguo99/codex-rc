"""F24-104. Exercise stock session-order bodies and every anonymous v2 route on both runtimes."""

import argparse
import asyncio
from collections import Counter
import json
from pathlib import Path
import subprocess

import rust_contract
from rust_diff import API, PUBLIC, ROOT, check, compare

SESSION = [{"WebSession": []}]
OPTIONAL = {"GET /api/v2/auth/session", "POST /api/v2/auth/logout"}
GUEST = {"GET " + API + p for p in PUBLIC - {"auth/session"}} | {
    "POST " + API + "auth/" + p for p in ("login", "register", "recover", "account-tickets/consume")
}


def catalog():
    paths = json.loads((ROOT / "docs/api-v2.json").read_bytes())["paths"]
    check(len(paths) == 94, "path count changed")
    expected = {}
    for path, operations in paths.items():
        for verb, op in operations.items():
            method = verb.upper() + " " + path
            security = [{}, *SESSION] if method in OPTIONAL else [] if method in GUEST else SESSION
            check(op["security"] == security, ("authentication", method))
            codes = [int(code) for code in op["responses"] if code.startswith("2")]
            check(len(codes) == 1 and method not in expected, ("success status", method))
            expected[method] = codes[0]
    declared = {m + " " + path: code for path, _, verbs, code, _ in rust_contract.routes() for m in verbs}
    extension = declared.pop("POST /api/v2/enroll-macos-ssh")
    check(extension == 201 and len(expected) == 114 and expected == declared, "method, path or status drift")
    check(Counter(expected.values()) == {200: 101, 201: 10, 202: 3}, "declared status counts")
    return expected


def check_observed(label, expected, result):
    sample = result["anonymous"]
    actual = sample["statuses"]
    check(actual.keys() == expected.keys(), (label, "incomplete probe"))
    missing = sorted(route for route, code in actual.items() if code in (404, 405))
    check(not missing, (label, "unregistered", missing))
    check(not sample["placeholders"], (label, "explicit placeholder", sample["placeholders"]))
    check(
        not sample["deviations"] and not result["failures"] and not result["knownGaps"],
        (label, result["failures"], result.get("errors", {})),
    )
    check(
        result["H114"]
        == {
            "single": {"status": 200, "revisionDelta": [1]},
            "cross": {"status": 200, "revisionDelta": [1, 1]},
        },
        (label, "nonempty ranks"),
    )
    return dict(
        registered=len(actual),
        missing=missing,
        placeholders=sample["placeholders"],
        anonymous=dict(Counter(actual.values())),
        validationFirst=len(sample["validationFirst"]),
    )


async def exercise(binary, dist):
    expected = catalog()
    inventory = json.loads(subprocess.check_output([binary, "--list-stubs"], timeout=10))
    check(
        inventory["apiVersion"] == 2
        and not inventory["routes"]
        and not inventory["partial"]
        and not inventory["websocket"],
        "declared pending operations",
    )
    reports = await compare(binary, dist)
    summary = {label: check_observed(label, expected, result) for label, result in reports.items()}
    check(not rust_contract.placeholders, "placeholder success")
    rust_contract.finish()
    print(json.dumps(summary, sort_keys=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", required=True, type=Path)
    options = parser.parse_args()
    asyncio.run(exercise(options.binary.resolve(strict=True), options.dist.resolve(strict=True)))
