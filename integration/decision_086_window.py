"""019 INT-086. Hold the synthetic SFTP rename reply, or withhold a verified 201 at the client adapter."""

import argparse
import os
from pathlib import Path

from batch import ROOT, require
from candidate_controls import bound
import decision_086 as first
from scripts.build.common import digest
from timing_review import change

PINS = first.PINS
JOBS = ("adapter", "held")
CASES = {"decision_086_window_probe": "INT-086"}
SCRIPT = "decision_086_probe.py"
INITIAL = """        if kind == "overlap":
            task = asyncio.create_task(actor.send(first))
            try:
                await asyncio.wait_for(reached.wait(), 10)
                before = sample()
                retry = await second()
                after = sample()
                check(not task.done(), "lost overlap")
            finally:
                release.set()
                initial = await task
        else:
            if kind == "lost":
                initial = None
                await lost_reply(first, db.parent / "tls.crt", disconnect)
            else:
                initial = await actor.send(first)
            before = sample()
            retry = await second()
            after = sample()"""
CONTROL = """        upstream = []
        if kind == "adapter":
            import httpx

            class Withhold(httpx.AsyncBaseTransport):
                async def handle_async_request(self, request):
                    reply = await actor.send(request)
                    project.published(reply, name, PAYLOAD, version)
                    upstream.append(reply.status_code)
                    raise httpx.ReadError("synthetic loss", request=request)

            async with httpx.AsyncClient(transport=Withhold()) as client:
                try:
                    await client.send(first)
                except httpx.ReadError:
                    check(upstream == [201], "missing upstream receipt")
                else:
                    raise AssertionError("unexpected downstream receipt")
        else:
            await lost_reply(first, db.parent / "tls.crt", disconnect)
            check(reached.is_set() and not released.is_set(), "rename not blocked")
        try:
            before = sample()
            retry = await second()
            after = sample()
            check(not released.is_set(), "released before retry")
        finally:
            release.set()
            if kind == "held":
                await asyncio.wait_for(released.wait(), 10)"""


def instrument(path):
    require(
        digest(path) == "58ae7c2749a167de0009fc3336ccadf67cb22d1431aeb6bc7c4f1582e5694018",
        "Review the original probe",
    )
    source = path.read_text()
    for old, new in (
        (INITIAL, CONTROL),
        ("    def published(server,", "    released = asyncio.Event()\n\n    async def published(server,"),
        ('if kind == "lost" and disconnect:', 'if kind == "held" and disconnect:'),
        (
            "            disconnect.pop().transport.abort()",
            """            disconnect.pop().transport.abort()
            reached.set()
            await asyncio.wait_for(release.wait(), 10)
            released.set()""",
        ),
        (
            "    if initial is not None and initial.status_code == 201:\n        project.published(initial, name, PAYLOAD, version)\n",
            "",
        ),
        (
            "first=initial.status_code if initial is not None else 0,\n        dropAfterRename=initial is None,",
            'first=0,\n        dropAfterRename=kind=="held",\n        upstream=upstream,\n        held=kind=="held",',
        ),
        (
            '(("sequence", "first.bin"), ("overlap", "overlap.bin"), ("lost", "held.bin"))',
            '(("adapter", "receipt.bin"), ("held", "held.bin"))',
        ),
    ):
        source = change(source, old, new)
    return source


def prepare(folder, group, pins):
    fields = first.prepare(folder, group, pins)
    script = folder / "decision_086_window_probe.py"
    script.write_text(instrument(folder / SCRIPT))
    return fields | {path.name: digest(path) for path in (script, Path(first.__file__))}


observations = bound(first.observations, JOBS=JOBS, CASES=CASES)


def expected(kind, writes):
    require(kind in JOBS, "Unknown timing")
    row = first.expected("lost", writes)
    held = kind == "held"
    code = 429 if held else 409
    return row | dict(
        kind=kind,
        dropAfterRename=held,
        upstream=[] if held else [201],
        held=held,
        retry=code,
        code="HTTP_" + str(code),
    )


conforms = bound(first.conforms, JOBS=JOBS, CASES=CASES, expected=expected)
# Keep the same trusted manifest and sandbox checks.
fixed = first.service.fixed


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
        first.service.run,
        PINS=PINS,
        CASES=CASES,
        prepare=prepare,
        observations=observations,
        conforms=conforms,
        __file__=__file__,
    )
    raise SystemExit(run("019", a.matrix.resolve(strict=True), a.output.absolute()))
