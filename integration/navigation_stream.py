"""Induce a real truncated H064 read in a private 013 B fixture, preserving all page assertions."""

import argparse
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import sys
from types import SimpleNamespace

from batch import FE, ROOT, git, require
import blank_012 as blank
from candidate_controls import bound
import navigation_013 as newer
import navigation_delays as delays
import navigation_recovery as recovery
from navigation_review import VIEWS, attempts, source_inputs
import navigation_trace as trace
import paired
from scripts.build.common import digest

PYTHON = "fe13_blank_pair.py"
CASE = "body-cancel"
MARKER = "integration-h064-response-truncated"
BODY = """            payload = bytearray()
            async def after_reload(message):
                if message["type"] == "http.response.start":
                    assert message["status"] == 200 and not reloading.is_set() and not observed["held"]
                    assert hold_body and cancel_first
                    observed["held"] += 1
                    return await send(message)
                assert message["type"] == "http.response.body"
                payload.extend(message.get("body", b""))
                assert len(payload) < 65536
                if message.get("more_body"):
                    return
                assert len(payload) > 1 and not reloading.is_set()
                # Forward a prefix of the real body. Uvicorn must close this incomplete response.
                await send(dict(message, body=bytes(payload[:-1]), more_body=True))
                await asyncio.wait_for(reloading.wait(), timeout=9)
                await asyncio.sleep(0.06)
                print("integration-h064-response-truncated", file=sys.stderr, flush=True)

"""


def design():
    pins, _ = newer.reviewed("013")
    fixtures = {}
    for file in (PYTHON, trace.FILE):
        data = git(ROOT, "show", pins[FE] + ":" + blank.PREFIX + file)
        require(sha256(data).hexdigest() == newer.DRIVERS[file], "Unreviewed fixture")
        if file == PYTHON:
            start = b"            async def after_reload(message):"
            end = b"            return await app(scope, receive, after_reload)"
            require(
                data.count(start) == data.count(end) == 1 and data.index(start) < data.index(end),
                "Unknown gate",
            )
            instrument = data[: data.index(start)] + BODY.encode() + data[data.index(end) :]
        else:
            instrument = trace.observe(data, newer.DRIVERS[file])
        fixtures[file] = instrument
    return fixtures, {name: sha256(data).hexdigest() for name, data in fixtures.items()}


def observations(raw, code, group, case, *args):
    require(group == "B" and case == CASE, "Only run the B body-cancel gate")
    result = trace.observations(raw, code, group, case, *args)
    count = raw.splitlines().count(MARKER.encode())
    require(count <= 1 and (not result["passed"] or count == 1), "Unconfirmed cut")
    return dict(**result, truncated=count)


def run():
    fixtures, keys = design()

    def prepare(*args):
        src, env = paired.prepare(*args)
        require(not (src / ".git").exists(), "Private copy required")
        for name, data in fixtures.items():
            path = src / blank.PREFIX / name
            require(path == path.resolve() and digest(path) == newer.DRIVERS[name], "Changed fixture")
            path.write_bytes(data)
        return src, env

    module = SimpleNamespace(**(vars(paired) | dict(prepare=prepare)))
    return bound(
        blank.main,
        CASES=(CASE,),
        DRIVERS=newer.DRIVERS | keys,
        projection=bound(recovery.projection, reviewed=newer.inputs),
        paired=module,
        command=delays.command,
        observations=observations,
    )()


def publish():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("matrix", "folder", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--repeat", type=Path, nargs="+", default=[])
    a = parser.parse_args()
    _, book, builds = source_inputs("013", a.matrix.resolve(strict=True))
    _, keys = design()
    builds["B"] = (*builds["B"][:2], keys[PYTHON])
    rules = SimpleNamespace(observations=observations)
    required = set(product("B", (CASE,), paired.ENGINES, VIEWS))
    first = attempts([a.folder], required, rules, book, builds)
    bad = {k for k, r in first.items() if not r["passed"]}
    repeat = attempts(a.repeat, bad, rules, book, builds) if bad or a.repeat else {}
    report = dict(
        batch=book["batch"],
        tool=digest(Path(__file__)),
        fixtures=keys,
        sources=newer.DRIVERS,
        first=list(first.values()),
        retest=list(repeat.values()),
    )
    with a.output.open("x") as f:
        print(json.dumps(report, sort_keys=True, indent=2), file=f)
    print(len(first), len(bad), len(repeat), sum(not r["passed"] for r in repeat.values()))


if __name__ == "__main__":
    require(len(sys.argv) > 1 and sys.argv[1] in ("run", "publish"), "run or publish")
    sys.exit((run if sys.argv.pop(1) == "run" else publish)())
