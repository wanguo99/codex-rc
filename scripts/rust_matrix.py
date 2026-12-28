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
import sys
from unittest.mock import patch

from rust_inventory import CATALOG, ROOT, read, require, scenarios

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


def digest(binary):
    with binary.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def transports():
    return {k: row["transport"][0] for k, row in read("contracts/web.jsonl").items() if k.startswith("H")}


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
    candidate = digest(binary)
    # Resolve only known templates, including for 4xx which validate() skips.
    patterns = [
        (method, compile_path(path)[0], path, key)
        for key, route in transports().items()
        for method, path in [route.split(" ", 1)]
    ]
    observations = set()
    active = {}
    validate = rust_contract.validate
    templates = {route: key for key, route in transports().items()}

    def isolated(side, template, code):
        require(
            side in ("rust", "python") and template in templates and type(code) is int and 200 <= code < 300,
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
    require(candidate == digest(binary), "Candidate executable changed during test")
    return {
        "format": FORMAT,
        "inventory": CATALOG,
        "binarySha256": candidate,
        "script": test.name,
        "observations": sorted(observations),
    }


def report(files, phase="P0"):
    require(phase in PHASES, "Unknown inventory phase")
    queue, _, _ = scenarios()
    features = {
        k: {"operations": t["operations"], "interactions": t["interactions"]}
        for k, t in queue.items()
        if t["priority"] == phase
    }
    operations = {key for t in features.values() for key in t["operations"]}
    pages = sorted(key for key in operations if key.startswith("P"))
    interactions = {key for t in features.values() for key in t["interactions"]}
    catalog = transports()
    http = {k: {"route": catalog[k]} for k in sorted(operations) if k.startswith("H")}
    counts = dict(F=len(features), H=len(http), P=len(pages), W=len(interactions))
    require(tuple(counts.values()) == PHASES[phase], f"{phase} inventory changed")

    scripts = {}
    candidate = None
    for file in files:
        data = json.loads(file.read_bytes())
        require(data["format"] == FORMAT and data["inventory"] == CATALOG, "Incompatible capture")
        require(re.fullmatch("[0-9a-f]{64}", data["binarySha256"]), "Invalid candidate digest")
        if candidate is None:
            candidate = data["binarySha256"]
        require(candidate == data["binarySha256"], "Do not combine different candidates")
        name = data["script"]
        require(SCRIPT.fullmatch(name) and name not in scripts, "Invalid or duplicate test script")
        scripts[name] = set()
        for key, side, kind, code in data["observations"]:
            require(
                key in catalog
                and side in SIDES
                and type(code) is int
                and 100 <= code <= 599
                and kind == category(code, kind == "placeholder"),
                "Invalid observation",
            )
            if key in http:
                scripts[name].add(key)
                evidence = http[key].setdefault(side, {}).setdefault(kind, {})
                evidence.setdefault(name, []).append(code)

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
