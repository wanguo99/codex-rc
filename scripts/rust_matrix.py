"""Collect existing rust_contract observations and report per-phase HTTP coverage.

Use python -B scripts/rust_matrix.py capture --output <new.json> --
scripts/test_rust_history.py <binary> --dist <dist> for one script.
Keep the original arguments, including --binary where required.
Run report [--phase P0] <capture.json> ... [--output <new.json>] on one candidate's captures.
No extra HTTP hooks are installed. Raw clients, browsers and subprocesses can
exercise routes without producing observations here.
"""

import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import stat
import sys
from unittest.mock import patch

from rust_baseline import LATEST, LATEST_PARENT, MAIN, TOOL
from rust_baseline import LATEST_PROOF as PROOF
from rust_inventory import CATALOG, PRODUCT, ROOT, read, scenarios

SIDES = ("rust", "python", "mixed")
SCRIPT = re.compile(r"test_rust_[a-z0-9_]+\.py")
FORMAT = "rust-contract-v1"
# Contract counts for the pinned task catalog. Changing the baseline requires
# explicit review even when the numbers of implemented features increase.
PHASES = {
    "P0": (154, 45, 2, 402),
    "P1": (136, 25, 0, 173),
    "P2": (110, 16, 0, 262),
    "P3": (123, 26, 0, 799),
    "P4": (147, 24, 0, 894),
    "P5": (150, 14, 0, 1062),
    "P6": (122, 8, 1, 120),
}
FIELDS = {"format", "inventory", "script", "binarySha256", "observations"}
# Reviewed HTTP bindings and task assignments. Counts alone cannot detect
# renumbering or a previous schedule with the same phase totals.
HTTP_SHA256 = "6ef150f0b55a8221c5b0f87f4792ad1c4053553565a6cd2f2766761f749ae359"
PHASE_SHA256 = "d297c87710f2d241ab815381bee6f4b046bffd7e65dd342fb81cfceb8ee2e06e"
SOURCE_DIGESTS = {
    "docs/api-v2.json": "ff18f5feb7df5cbe0ec2c581530db0cec0fbe2fd499c6011585ea3b0cc100097",
    "docs/events-v2.json": "d4f70dcd71c69973cb245af91813dbbb071297e5b7260bec5b2b76cd2bb62470",
    "docs/product-inventory/contracts/web.jsonl": "a465ea7f8514a28597a840078cf077083fc43b22a1c4de701866dd171bf5e174",
    "docs/product-inventory/features/F24.jsonl": "e57f8f20947cfb8b3f8a6dcb0240eb6627ace2a93881c5348cfd6d952e28f34e",
    "docs/product-inventory/gaps/tasks.jsonl": "7e9b84f730b0144aaf1a8e6b48cb703971b3383ec2bd040d038e5955ec005a80",
}


class Invalid(ValueError):
    """Only constant codes and known suite names may reach the report."""

    def __init__(self, code, suite=None):
        super().__init__(code)
        self.code, self.suite = code, suite


def require(condition, code, suite=None):
    if not condition:
        raise Invalid(code, suite)


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "duplicate_json_key")
    return obj


def decode(raw):
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=unique, parse_constant=reject_constant)
    except (json.JSONDecodeError, UnicodeError, RecursionError):
        raise Invalid("invalid_json") from None


def reject_constant(_):
    raise Invalid("invalid_json_number")


def stamp(path):
    info = path.lstat()
    return (info.st_dev, info.st_ino, info.st_mode, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def read_file(path, *, candidate=False):
    before = stamp(path)
    require(stat.S_ISREG(before[2]), "not_regular_file")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        info = os.fstat(stream.fileno())
        require((info.st_dev, info.st_ino) == before[:2], "changed_input")
        if candidate:
            require(info.st_size > 0, "empty_candidate")
            result = hashlib.file_digest(stream, "sha256").hexdigest()
        else:
            require(info.st_nlink == 1 and info.st_size <= 16 * 1024 * 1024, "invalid_evidence_file")
            result = stream.read(info.st_size + 1)
            require(len(result) == info.st_size, "changed_input")
    require(stamp(path) == before, "changed_input")
    return result


def read_capture(path, contract, name=None, digest=None):
    obj = decode(read_file(path))
    require(isinstance(obj, dict) and set(obj) == FIELDS, "invalid_capture", name)
    require(obj["format"] == FORMAT and obj["inventory"] == CATALOG, "wrong_catalog", name)
    candidate = obj["binarySha256"]
    require(
        isinstance(candidate, str)
        and re.fullmatch("[0-9a-f]{64}", candidate)
        and (digest is None or candidate == digest),
        "wrong_candidate",
        name,
    )
    script = obj["script"]
    require(
        isinstance(script, str)
        and SCRIPT.fullmatch(script)
        and (name is None or script == f"test_rust_{name}.py"),
        "wrong_script",
        name,
    )
    rows = obj["observations"]
    require(isinstance(rows, list), "invalid_observations", name)
    seen = set()
    for row in rows:
        require(isinstance(row, list) and len(row) == 4, "invalid_observation", name)
        key, side, kind, code = row
        require(
            isinstance(key, str)
            and key in contract
            and side in SIDES
            and type(code) is int
            and 100 <= code <= 599
            and kind == category(code, kind == "placeholder")
            and (kind != "checked" or code == contract[key][1]),
            "invalid_observation",
            name,
        )
        require(tuple(row) not in seen, "duplicate_observation", name)
        seen.add(tuple(row))
    return script, candidate, seen


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def http_contract():
    """Check the active source inputs even in the Git-free capture namespace."""
    require(CATALOG == PRODUCT == LATEST, "wrong_catalog")
    proof = decode(read_file(PROOF))
    require(
        proof["mergeBase"] == MAIN
        and proof["devtoolSha256"] == TOOL
        and isinstance(proof["sources"], dict)
        and proof["sources"].keys() == {LATEST_PARENT, LATEST},
        "wrong_catalog",
    )
    locks = proof["sources"][LATEST]["sha256"]
    # 023 clarifies response semantics without changing the HTTP route fingerprint.
    # Both source and receipt must match the reviewed revision without access to Git.
    sources = {}
    for path, expected in SOURCE_DIGESTS.items():
        raw = read_file(ROOT / path)
        require(
            locks[path] == expected == hashlib.sha256(raw).hexdigest(),
            "wrong_contract_source"
            if path in ("docs/api-v2.json", "docs/events-v2.json")
            else "wrong_catalog",
        )
        sources[path] = raw
    raw = sources["docs/api-v2.json"]
    successes = {}
    for path, methods in decode(raw)["paths"].items():
        for method, operation in methods.items():
            codes = [int(code) for code in operation["responses"] if code.startswith("2")]
            require(len(codes) == 1, "invalid_http_catalog")
            successes[f"{method.upper()} {path}"] = codes[0]
    result = {}
    for key, row in read("contracts/web.jsonl").items():
        if key.startswith("H"):
            routes = row["transport"]
            require(len(routes) == 1 and routes[0] in successes, "invalid_http_catalog")
            result[key] = (routes[0], successes[routes[0]])
    require(
        len(result) == len(successes) == 114 and fingerprint(result) == HTTP_SHA256, "invalid_http_catalog"
    )
    return result


def transports():
    return {key: route for key, (route, _) in http_contract().items()}


def phase_operations(tasks):
    phases = {phase: set() for phase in PHASES}
    assignments = {}
    for key, task in tasks.items():
        phase = task["priority"]
        require(phase in phases, "phase_mapping_changed")
        phases[phase].update(op for op in task["operations"] if op.startswith("H"))
        # Both readers share 940 ordered tasks. Only scenarios() adds two P5
        # reviews. P6-10 differs in directChecks even with identical HTTP sets.
        if task["order"] is not None:
            assignments[key] = [phase, task["directChecks"], sorted(task["operations"])]
    binding = {"phases": {phase: sorted(keys) for phase, keys in phases.items()}, "tasks": assignments}
    require(
        all(len(keys) == PHASES[phase][1] for phase, keys in phases.items())
        and fingerprint(binding) == PHASE_SHA256,
        "phase_mapping_changed",
    )
    return phases


def category(code, stub):
    if stub:
        return "placeholder"
    if 200 <= code < 300:
        return "checked"
    if code >= 500:
        return "error"
    if code >= 400:
        return "rejected"
    return "other"


@contextmanager
def reference_responses():
    """Recognize only ASGI responses produced by the reference factory in this capture."""
    from weakref import WeakSet

    import httpx
    from codex_rc.server import web

    factory = web.create_app
    send = httpx.ASGITransport.handle_async_request
    apps = WeakSet()
    responses = WeakSet()

    def create(*args, **kwargs):
        app = factory(*args, **kwargs)
        apps.add(app)
        return app

    async def handle(transport, request):
        response = await send(transport, request)
        if transport.app in apps:
            responses.add(response)
        return response

    with (
        patch.object(web, "create_app", create),
        patch.object(httpx.ASGITransport, "handle_async_request", handle),
    ):
        yield responses


def capture(command):
    import rust_contract
    import rust_diff
    import rust_diff_python
    import rust_matrix_container
    from starlette.routing import compile_path

    require(len(command) >= 2 and command[0] == "--", "Expected -- scripts/test_rust_*.py ...")
    test = Path(command[1])
    require(
        SCRIPT.fullmatch(test.name) and test.resolve() == ROOT / "scripts" / test.name,
        "Expected one local Rust test script",
    )
    position = command.index("--binary") + 1 if "--binary" in command else 2
    require(len(command) > position, "Missing candidate binary")
    binary = Path(command[position]).resolve(strict=True)
    candidate = read_file(binary, candidate=True)
    contract = http_contract()
    # Resolve only known templates, including for 4xx which validate() skips.
    patterns = [
        (method, compile_path(path)[0], path, key)
        for key, (route, _) in contract.items()
        for method, path in [route.split(" ", 1)]
    ]
    observations = set()
    active = {}
    validate = rust_contract.validate
    templates = {route: key for key, (route, _) in contract.items()}

    def isolated(side, template, code):
        require(
            side in ("rust", "python")
            and template in templates
            and type(code) is int
            and code == contract[templates[template]][1],
            "Invalid container sample",
        )
        observations.add((templates[template], side, "checked", code))

    def observe(response):
        result = validate(response)
        method = response.request.method
        url = response.request.url
        for verb, regex, path, key in patterns:
            if verb != method or not regex.fullmatch(url.path):
                continue
            side = active.get(url.port, "mixed") if url.host == "127.0.0.1" else "mixed"
            if response in reference:
                side = "python"
            code = response.status_code
            kind = category(code, response.headers.get("x-rc-stub") == "true")
            if kind != "checked" or (method, path) in rust_contract.checked:
                observations.add((key, side, kind, code))
            break
        return result

    def track(start, side):
        @contextmanager
        def service(directory, port, *args, **kwargs):
            with start(directory, port, *args, **kwargs) as original:
                active[port] = side
                try:
                    yield original
                finally:
                    active.pop(port, None)

        return service

    python = track(rust_diff_python.start_python, "python")
    with (
        reference_responses() as reference,
        patch.object(rust_diff, "start_python", python),
        patch.object(rust_diff_python, "start_python", python),
        patch.object(rust_diff, "start_rust", track(rust_diff.start_rust, "rust")),
        patch.object(rust_contract, "validate", observe),
        patch.object(rust_matrix_container, "receiver", isolated),
        patch.object(sys, "argv", command[1:]),
    ):
        try:
            runpy.run_path(str(test), run_name="__main__")
        except SystemExit as error:
            if error.code not in (None, 0):
                raise

    # Even a script without finish() must never contribute invalid model results.
    require(not rust_contract.issues, "Reference contract reported issues")
    require(candidate == read_file(binary, candidate=True), "Candidate executable changed during test")
    require(contract == http_contract(), "changed_contract")
    return {
        "format": FORMAT,
        "inventory": CATALOG,
        "binarySha256": candidate,
        "script": test.name,
        "observations": sorted(observations),
    }


def report(files, phase="P0"):
    require(phase in PHASES, "Unknown inventory phase")
    catalog = http_contract()
    queue, _, _ = scenarios()
    require(
        all(t["inventoryCommit"] == CATALOG and t["productCommit"] == PRODUCT for t in queue.values()),
        "wrong_catalog",
    )
    phase_http = phase_operations(queue)[phase]
    features = {
        k: {"operations": t["operations"], "interactions": t["interactions"]}
        for k, t in queue.items()
        if t["priority"] == phase
    }
    operations = {key for t in features.values() for key in t["operations"]}
    pages = sorted(key for key in operations if key.startswith("P"))
    interactions = {key for t in features.values() for key in t["interactions"]}
    http = {k: {"route": catalog[k][0]} for k in sorted(phase_http)}
    counts = dict(F=len(features), H=len(http), P=len(pages), W=len(interactions))
    require(tuple(counts.values()) == PHASES[phase], f"{phase} inventory changed")

    scripts = {}
    candidate = None
    for file in files:
        name, candidate, rows = read_capture(file, catalog, digest=candidate)
        require(name not in scripts, "Duplicate test script")
        scripts[name] = set()
        for key, side, kind, code in sorted(rows):
            if key in http:
                scripts[name].add(key)
                evidence = http[key].setdefault(side, {}).setdefault(kind, {})
                evidence.setdefault(name, []).append(code)
    require(scripts, "missing_captures")

    coverage = {}
    for side in SIDES:
        checked = [key for key, row in http.items() if "checked" in row.get(side, {})]
        missing = [key for key in http if key not in checked]
        coverage[side] = {
            "checkedCount": len(checked),
            "checked": checked,
            "uncovered": missing,
            "observedWithoutCheck": [key for key in missing if side in http[key]],
            "unobserved": [key for key in missing if side not in http[key]],
        }
    both = sorted(set(coverage["rust"]["checked"]) & set(coverage["python"]["checked"]))
    return {
        "inventory": CATALOG,
        "binarySha256": candidate,
        "staticOnly": {"counts": counts, "pages": pages, "features": features},
        "scripts": sorted(scripts),
        f"without{phase}Observations": sorted(name for name, keys in scripts.items() if not keys),
        "http": {"coverage": coverage, "checkedOnBoth": both, "evidence": http},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    collect = modes.add_parser("capture")
    collect.add_argument("--output", required=True, type=Path)
    collect.add_argument("command", nargs=argparse.REMAINDER)
    summary = modes.add_parser("report")
    summary.add_argument("--phase", choices=PHASES, default="P0")
    summary.add_argument("--output", type=Path)
    summary.add_argument("files", nargs="+", type=Path)
    args = parser.parse_args()
    if args.output:
        require(not args.output.exists(), "Output already exists")
    if args.mode == "capture":
        require(__debug__, "Run the original script with assertions enabled")
        sys.path.insert(1, str(ROOT / "backend"))
        result = capture(args.command)
    else:
        result = report(args.files, args.phase)
    text = json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    if args.output:
        with open(args.output, "x", encoding="utf-8", opener=lambda p, flags: os.open(p, flags, 0o600)) as f:
            f.write(text)
    else:
        sys.stdout.write(text)


if __name__ == "__main__":
    main()
