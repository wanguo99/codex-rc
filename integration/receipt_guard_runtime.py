"""One additional 010 B Firefox binding attempt with a bounded process exit observation."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from unittest.mock import patch

import receipt_guard_run as runner
from batch import require
from receipt_guard import audit_row, flags
from receipt_guard_probe import MILESTONES, once
from receipt_guard_run import sources as baseline
from rollup import tls_files
from scripts.build.common import digest

# Keep the old click, error handling, time limit and exceptional exit. An exit
# observer writes only an integer to the child's already captured error pipe.
STEP = """import { writeSync } from 'node:fs'
process.on('exit', () => writeSync(2, '\\nRG-last:' + (audit.binding?.steps.length ?? 0) + '\\n'))
"""
STATUS = """    # Original error messages never leave this temporary process.
    markers = [s[8:] for s in _.splitlines() if s.startswith(b"RG-last:") and s[8:].isdigit()]
    clues = {key: flag in _ for key, flag in _CLASSIFY.items()}
    print("RG-exit " + json.dumps(dict(
        nodeExit=process.returncode, hasOutput=bool(output),
        steps=int(markers[0]) if len(markers) == 1 else None, clues=clues, **dist,
    )), flush=True)
"""
CLASSIFY = {
    "uncaught": b"triggerUncaughtException",
    "timeout": b"TimeoutError",
    "routeFetch": b"route.fetch:",
    "routeFulfill": b"route.fulfill:",
    "closed": b"has been closed",
    "context": b"Execution context was destroyed",
    "bindingFrame": b"/terminal_binding_pair.mjs:",
    "playwright": b"playwright",
    "connectionReset": b"ECONNRESET",
    "requestCancelled": b"NS_BINDING_ABORTED",
    "unhandled": b"UnhandledPromiseRejection",
    "targetClosed": b"TargetClosedError",
    "connectionClosed": b"Connection closed",
    "protocol": b"Protocol error",
    "typeError": b"TypeError",
    "assertion": b"AssertionError",
}
ONE = ["binding", "firefox", "desktop"]


def instrument(drivers):
    name = "terminal_binding_pair.mjs"
    runtime = "runtime_pair.py"
    stage = drivers[name].decode()
    require("trace.steps.push('retired')" in stage and "trace.automatic" not in stage, "Old click required")
    source = drivers[runtime].decode()
    require(
        "output, _ = await asyncio.wait_for(process.communicate(payload), 120)" in source, "Different pipe"
    )
    body = once(source, "    if not output:\n", STATUS + "    if not output:\n")
    body = once(body, "async def probe(", "_CLASSIFY = " + repr(CLASSIFY) + "\n\nasync def probe(")
    compile(body, runtime, "exec")
    return {name: (STEP + stage).encode(), runtime: body.encode()}


def sources(number, group, matrix, diagnostic):
    require((number, group, diagnostic) == ("010", "B", True), "Out of scope")
    version, target, build, binding, drivers = baseline(number, group, matrix, diagnostic)
    for name, body in instrument(drivers).items():
        binding["copies"][name] = sha256(body).hexdigest()
        drivers[name] = body
    binding["tools"][Path(__file__).name] = digest(Path(__file__))
    return version, target, build, binding, drivers


def audit(matrix, folder):
    _, target, build, binding, _ = sources("010", "B", matrix.resolve(strict=True), True)
    metadata = json.loads((folder / "inputs.json").read_bytes())
    require(metadata == dict(binding=binding, selected=[ONE]), "Wrong fixture or input")
    item = json.loads((folder / "attempts.jsonl").read_bytes())
    require([item[k] for k in ("case", "engine", "view")] == ONE, "Wrong binding profile")
    web = tls_files(target / "frontend/dist")
    row = audit_row(folder, item, "B", "observed", build, web, binding["batch"])
    content = (folder / ("-".join(ONE) + ".log")).read_bytes()
    require(sha256(content).hexdigest() == row["log"], "Log changed")
    (status,) = (json.loads(s[8:]) for s in content.splitlines() if s.startswith(b"RG-exit "))
    require(all(status.pop(k) == v for k, v in web.items()), "Served files changed")
    require(
        status.keys() == {"nodeExit", "hasOutput", "steps", "clues"}
        and type(status["nodeExit"]) is int
        and status["hasOutput"] is row["assets"]
        and (status["hasOutput"] or status["nodeExit"] == row["emptyExit"]),
        "Wrong runtime counters",
    )
    count = status["steps"]
    require(count is None or (type(count) is int and 0 <= count <= len(MILESTONES)), "Unexpected markers")
    if count is not None:
        status["milestones"] = [step for step, _ in MILESTONES][:count]
        if "binding" in row:
            require(status["milestones"] == row["binding"]["steps"], "Different milestones")
    flags(status["clues"], CLASSIFY)
    return dict(profile=binding, attempt=row, runtime=status)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--audit", type=Path)
    parser.add_argument("--check", action="store_true")
    a = parser.parse_args()
    if a.audit:
        body = json.dumps(audit(a.matrix, a.folder.resolve(strict=True)), sort_keys=True, indent=2) + "\n"
        if a.check:
            require(a.audit.read_text() == body, "Different publication")
        else:
            with a.audit.open("x") as out:
                out.write(body)
        return 0
    require(not a.check and __debug__ and os.geteuid() and sys.prefix != sys.base_prefix, "Use private venv")
    with patch.object(runner, "sources", sources):
        return runner.run(
            argparse.Namespace(
                number="010",
                group="B",
                matrix=a.matrix,
                folder=a.folder,
                diagnostic=True,
                cases=[ONE[0]],
                engines=[ONE[1]],
                views=[ONE[2]],
            )
        )


if __name__ == "__main__":
    sys.exit(main())
