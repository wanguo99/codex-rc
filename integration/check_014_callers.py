"""Separate 014 Chromium diagnostic. Use the 013 trigger and untouched sequence equality."""

import argparse
from hashlib import sha256
from pathlib import Path

from batch import require
from candidate_controls import bound
import check_014 as now
import check_014_prior as old
from scripts.build.common import digest

NAME = "check-014-callers.test.mjs"
LANE = "callers"


def projection():
    source = old.original().decode()
    begin = "      const sequence = []"
    end = "        page.off('request', started)"
    require(source.count(begin) == source.count(end) == 1, "Changed observer locations")
    # No command refresh is forced in this control. Take the snapshot after the
    # original assertion (also on failure), before releasing any held reads.
    text = "import { observeUpload } from './upload-observer.mjs'\n" + source
    text = text.replace(begin, "      await page.evaluate(observeUpload, false)\n" + begin)
    text = text.replace(
        end,
        end
        + """
        const wire = sequence.map(x => x === 'GET' ? 'GET' : 'POST')
        const methods = await page.evaluate(() => window.destination.calls.map(c => c.name))
        console.log('CHECK014 ' + JSON.stringify({event, methods, wire}))""",
    )
    return text.encode()


def fingerprints():
    return old.fingerprints() | dict(
        caller=dict(driver=digest(Path(__file__)), trace=sha256(projection()).hexdigest())
    )


def binding(matrix):
    targets, meta = now.binding(matrix)
    return targets, meta | fingerprints()


def profiles(lane):
    require(lane == LANE, "Chromium caller control only")
    return [f"B-chromium-callers{n}" for n in (1, 2, 3)]


def arguments(lane, label):
    require(label in profiles(lane), "Unexpected caller control")
    engine, cmd = old.arguments(old.LANE, label.replace("callers", "prior"))
    return engine, [*cmd[:-1], str(now.PATH / NAME)]


def verify(src, meta, group):
    old.verify(src, meta, group)
    path = src / now.PATH / NAME
    require(path.resolve() == path, "Linked fixture")
    if not path.exists():
        with path.open("xb") as out:
            out.write(projection())
    observer = "upload-observer.mjs"
    require(
        digest(path) == meta["caller"]["trace"] and digest(path.with_name(observer)) == now.MOCK[observer],
        "Wrong observer",
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("matrix", type=Path)
    p.add_argument("folder", type=Path)
    p.add_argument("--retry", nargs="+")
    p.set_defaults(lane=LANE)
    run = bound(
        now.lab.run,
        profiles=profiles,
        arguments=arguments,
        verify=verify,
        binding=binding,
        fingerprints=fingerprints,
    )
    raise SystemExit(run(p.parse_args()))
