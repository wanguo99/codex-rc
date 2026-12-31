"""INT-086. Check packaged Python service shutdown with and without pending SFTP work."""

import argparse
import os
from pathlib import Path

from batch import ROOT, require
from candidate_controls import bound
import decision_086_window as window
from scripts.build.common import digest
from timing_review import change

PINS = {"019": (*window.PINS["019"][:2], "A")}
CASES = {"observe": "INT-086", "drain": "INT-086"}
JOBS = window.JOBS
SHUTDOWN = """        print("INT086 shutdown", *[int(x in log) for x in (
            b"Application shutdown complete.", b"Traceback", b"ERROR:", b"CancelledError",
            b"timeout graceful shutdown exceeded", b"Exception in ASGI application",
        )], flush=True)
"""


def drain(source):
    for old, new in (
        (
            "    released = asyncio.Event()",
            """    released = asyncio.Event()
    closed = asyncio.Event()
    holding = []
    delayed = []
    original_exit = real.exit

    def close(server):
        result = original_exit(server)
        if holding and server is holding[0]:
            closed.set()
        return result""",
        ),
        (
            "            disconnect.pop().transport.abort()",
            "            holding.append(server)\n            disconnect.pop().transport.abort()",
        ),
        (
            '        patch.object(real, "rename", published),',
            '        patch.object(real, "rename", published),\n        patch.object(real, "exit", close),',
        ),
        (
            "                await asyncio.wait_for(released.wait(), 10)",
            """                await asyncio.wait_for(released.wait(), 10)
        if kind == "held":
            await asyncio.wait_for(closed.wait(), 10)
            check(await project_view.select() == version, "directory moved")
            late = await second()
            delayed = [late.status_code, int(late.json().get("code") == "HTTP_409")]""",
        ),
        ("        upstream=upstream,", "        upstream=upstream,\n        afterClose=delayed,"),
    ):
        source = change(source, old, new)
    return source


def prepare(folder, group, pins):
    require(group == "A", "Expected original Python service")
    fields = window.prepare(folder, group, pins)
    original = folder / "decision_086_window_probe.py"
    observe = folder / "observe.py"
    observe.write_bytes(original.read_bytes())
    settled = folder / "drain.py"
    settled.write_text(drain(original.read_text()))
    launch = folder / "reconcile_state.py"
    assertion = '        assert b"Application shutdown complete." in log'
    launch.write_text(change(launch.read_text(), assertion, SHUTDOWN + assertion))
    return fields | {p.name: digest(p) for p in (observe, settled, launch, Path(window.__file__))}


observations = bound(window.observations, CASES=CASES)


def conforms(case, group, record):
    if case == "observe":
        return window.conforms(next(iter(window.CASES)), group, record)
    require(case == "drain", "Unknown case")

    def delayed(kind, writes):
        return window.expected(kind, writes) | dict(afterClose=[409, 1] if kind == "held" else [])

    return bound(window.conforms, CASES=CASES, expected=delayed)(case, group, record)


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
        window.first.service.run,
        PINS=PINS,
        CASES=CASES,
        prepare=prepare,
        observations=observations,
        conforms=conforms,
        __file__=__file__,
    )
    raise SystemExit(run("019", a.matrix.resolve(strict=True), a.output.absolute()))
