"""INT-010, B. Compare the old URL matcher and the selected H086 request on the same page."""

import argparse
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

from batch import ROOT, read_pins, require
from candidate_controls import bound
from evidence import checked_group, context
from paired import ENGINES
from priority_018 import PINS, PINS_SHA
from priority_018_web import outcome
from replay import Journal, interruptible
from scripts.build.artifacts import manifest
from scripts.build.common import digest
from web_lab import run_browser, setup_web

FIXTURE = "frontend/tests/workspace/delivery-boundaries.mjs"
SHA = "00b05428893bda49864412567432fbd520fd40db5439743b03d5d8dd5400b5a8"
TITLE = "W17-086 local previews require a verified control even after first paint · "
SUITES = {
    "original": [
        *(f"W17-010–012: pending, muted and nonblocking input hints at {width}" for width in [390, 1280]),
        "W17-052,083–084,117: reopening the same row never releases a delayed send",
        *(
            TITLE + cause
            for cause in ["detached", "403", "404", "403 · stale replies", "404 · stale replies"]
        ),
        *(
            "W17-122/125 directory refusal during retry retires this target before recheck · removed=" + value
            for value in ["false", "true"]
        ),
    ],
    "observe": [TITLE + "404", TITLE + "404 · stale replies"],
}
tap = bound(outcome, SUITES=SUITES)


def observe(text):
    """Append passive observations in a separate suite. Preserve every original assertion."""
    for anchor, extra in (
        (
            "const { page, controls, versions } = ctx",
            """
        const ids = new WeakMap(), readsSeen = [], posts = []
        let serial = 0
        page.on('request', q => {
          if (q.method() === 'GET' && q.url().endsWith('/targets/east/threads/shared/control'))
            ids.set(q, ++serial)
        })
        page.on('response', r => {
          if (r.request().method() === 'POST' && r.url().endsWith('/targets/east/threads/shared/messages'))
            posts.push(r.status())
        })
        const mark = r => [ids.get(r.request()), r.status(), r.request().headers()['x-fixture-prior'] === 'yes']""",
        ),
        (
            "page.on('request', started)",
            """
          const begin = serial
          let boundary
          const byPath = page.waitForResponse(path)
          byPath.catch(() => undefined)""",
        ),
        (
            "versions.west.epoch = epoch",
            """
              boundary = serial""",
        ),
        (
            """              publish(),
            ])""",
            """
            readsSeen.push([begin, boundary, mark(await byPath), mark(reply)])""",
        ),
        (
            "const oldDenial = overlap && (await earlierControl(page, cause))",
            """
        const hidden = ctx.commandWrites.length""",
        ),
        (
            "assert.equal(ctx.commandWrites.length, writes)",
            """
        console.log('RC_DELIVERY ' + JSON.stringify({
          overlap: !!overlap, reads: readsSeen, posts,
          writes: [writes, hidden, ctx.commandWrites.length],
          browser: page.context().browser().version()
        }))""",
        ),
    ):
        require(text.count(anchor) == 1, "Review observer location")
        text = text.replace(anchor, anchor + extra)
    return text


def validate(info, overlap):
    require(set(info) == {"overlap", "reads", "posts", "writes", "browser"}, "Unexpected diagnostics")
    require(
        info["overlap"] is overlap and re.fullmatch(r"\d+(?:\.\d+){1,3}", info["browser"]), "Wrong fixture"
    )
    require(
        info["posts"] == [409]
        and info["writes"] == [1, 1, 1]
        and all(type(n) is int for n in info["writes"]),
        "Changed dispatch",
    )
    previous = 0
    for (begin, boundary, old, selected), status, prior in zip(
        info["reads"], (404, 200), (200, 404), strict=True
    ):
        require(all(type(n) is int for n in (begin, boundary, old[0], selected[0])), "Invalid request")
        require(
            previous <= begin <= boundary < selected[0]
            and selected[1:] == [status, False]
            and selected[2] is False,
            "Wrong fresh receipt",
        )
        if overlap:
            require(
                previous < old[0] <= begin and old[1:] == [prior, True] and old[2] is True,
                "Missing prior receipt",
            )
        else:
            require(old == selected and old[2] is False, "Unexpected interference")
        previous = selected[0]


def parse(name, text, code):
    counts = tap(name, text, code)
    observations = [json.loads(value) for value in re.findall(r"^# RC_DELIVERY (.+)$", text, re.M)]
    if not code and name == "observe":
        require(len(observations) == 2, "Missing diagnostics")
        for index, item in enumerate(observations):
            validate(item, bool(index))
    return dict(tap=counts, observations=observations if not code and name == "observe" else [])


def execute(matrix, folder, browsers, journal):
    require(digest(PINS) == PINS_SHA, "Wrong pins")
    pins = read_pins(PINS)
    source = context(matrix, pins)
    target, proof = checked_group(matrix, source, "B")
    public = json.loads((ROOT / "docs/acceptance/018/matrix.json").read_bytes())
    require(source[0]["batch"] == public["batch"] and public["groups"]["B"] == proof, "Wrong build")
    journal.data.update(batch=public["batch"], pins=pins, runner=digest(Path(__file__)))
    journal.data["groups"]["B"] = {name: proof[name] for name in ("run", "frontendSha256", "binarySha256")}
    journal.phase = "prepare"
    journal.save("running")
    with TemporaryDirectory(dir=folder) as tmp:
        src, dist = setup_web(Path(tmp) / "lab", matrix, pins, target, "B")
        original = src / FIXTURE
        require(digest(original) == SHA, "Review changed delivery fixture")
        observed = original.with_name("delivery-observer.mjs")
        with observed.open("x") as out:
            out.write(observe(original.read_text()))
        journal.phase = "probe"
        for key in journal.keys:
            _, name, engine, _ = key
            journal.emit(key, "started")
            require(manifest(dist)["sha256"] == proof["frontendSha256"], "Changed Web")
            command = ["node", "--test", "--test-concurrency=1"]
            script = original
            if name == "observe":
                command.append("--test-name-pattern=^(?:" + "|".join(map(re.escape, SUITES[name])) + ")$")
                script = observed
            label = engine + "-" + name
            proc = run_browser(src, browsers, folder, engine, label, [*command, str(script)])
            log = folder / (label + ".log")
            fields = dict(exit=proc.returncode, log=digest(log), script=digest(script))
            try:
                fields.update(parse(name, log.read_text(), proc.returncode))
                state = "failed" if proc.returncode else "passed"
            except (ValueError, TypeError, IndexError, KeyError):
                state = "invalid-report"
            journal.emit(key, state, **fields)
            print(label, state, flush=True)
        require(manifest(dist)["sha256"] == proof["frontendSha256"], "Changed Web")


def run(matrix, folder, browsers):
    require(
        sys.platform == "linux" and os.geteuid() and __debug__ and sys.prefix != sys.base_prefix,
        "Use an unprivileged Linux venv",
    )
    require(
        folder.resolve() == folder
        and folder.is_relative_to(ROOT / ".local")
        and not any(folder.is_relative_to(p) for p in (matrix, browsers, Path(sys.prefix))),
        "Private output required",
    )
    os.umask(0o077)
    folder.mkdir(mode=0o700)
    keys = [("B", name, engine, "fixture") for engine in ENGINES for name in SUITES]
    journal = Journal(folder, keys)
    with interruptible():
        try:
            execute(matrix, folder, browsers, journal)
        except BaseException as error:
            journal.data["exception"] = type(error).__name__
            journal.failed = True
            journal.finish(isinstance(error, KeyboardInterrupt))
            raise
        journal.phase = "complete"
        journal.finish()
    return int(journal.failed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    args = parser.parse_args()
    sys.exit(
        run(args.matrix.resolve(strict=True), args.output.absolute(), args.browsers.resolve(strict=True))
    )
