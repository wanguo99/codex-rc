"""Repeat 018 C/D directory guards with a per-request observer, isolated Chromium only."""

from functools import partial
from pathlib import Path
from types import SimpleNamespace

from batch import require
from candidate_controls import bound
from evidence import checked_group, context
from goal_flows import replace_once
import replay
from scripts.build.common import digest
from upload_018 import fixed
import upload_018_paths as paths

CASES = ("visibleAfterFirst", "afterFirst")
# Half-open UTF-16 columns on line two. Each span stops before the next method.
ROLES = ("interaction", "directory", "command")
PROFILES = {
    "C": (
        "RcApp-I4y8iucp.js",
        "4563dfb29a56ae1d8253eabef1a5dddd4d5afb5eddf874f8bf803a1642d96a48",
        [(21998, 22237), (23303, 23436), (23700, 23865)],
    ),
    "D": (
        "RcApp-DUxkJO6V.js",
        "78df612c07dc13f8b19d32fe1d1a16e5974f931fdad406dc766ae05e6e27ce05",
        [(33841, 34000), (34846, 34962), (36105, 36204)],
    ),
}


def role(group, column):
    for name, (start, stop) in zip(ROLES, PROFILES[group][2], strict=True):
        if start <= column < stop:
            return name
    require(column == 0, "Unreviewed frame")
    return "unknown"


def source(matrix, group):
    data = context(matrix, fixed())
    target, proof = checked_group(matrix, data, group)
    asset, expected, _ = PROFILES[group]
    require(
        data[0]["batch"] == paths.BATCH and digest(target / "frontend/dist/assets" / asset) == expected,
        "Wrong 018 application chunk",
    )
    return proof


def fixtures(group, strict):
    import json

    asset, _, spans = PROFILES[group]
    config = json.dumps(dict(asset=asset, spans=spans), separators=(",", ":"))
    files = paths.fixtures()
    text = files[paths.PAIR].decode()

    def patch(old, new):
        nonlocal text
        text = replace_once(text, old, new)

    marker = "  const read = window.fetch"
    patch(
        marker, "  const profile = " + config + "\n" + Path(__file__).with_suffix(".mjs").read_text() + marker
    )
    patch(
        "    const response = await read(...args)",
        """    const origin = observeRead(args, row)
    const response = await read(...args)
    if (origin) { origin.arrived = stamp(); origin.status = response.status }""",
    )
    patch("      stats.queuedReads++", "      if (origin) origin.queued = stamp()\n      stats.queuedReads++")
    patch(
        "      stats.controls.push(",
        "      if (origin) origin.index = stats.sequence.length\n      stats.controls.push(",
    )
    patch(
        "        stats.heldPhase = row.phase",
        "        if (origin) origin.held = stamp()\n        stats.heldPhase = row.phase",
    )
    patch(
        "        stats.released++", "        if (origin) origin.released = stamp()\n        stats.released++"
    )
    patch(
        "    return response\n  }\n  if (scenario.startsWith('bad'))",
        "    if (origin) origin.delivered = stamp()\n    return response\n  }\n  if (scenario.startsWith('bad'))",
    )
    patch(
        "      stats.sequence.push('post')",
        """      const upload = {start: stamp(), kind: 'H101', sent: stats.sentSizes.length, choices: tracking.counters.choices}
      requests.push(upload)
      this.addEventListener('loadend', () => { upload.arrived = stamp(); upload.status = this.status }, {once:true})
      stats.sequence.push('post')""",
    )
    patch(
        "        await note.waitFor()\n        await more.waitFor()",
        "        await note.waitFor()\n        counts.noticed = true\n        await more.waitFor()",
    )
    patch(
        "    if (!counts.transport) counts.transport = await snapshot()",
        """    counts.origin = await page.evaluate(() => window.destinationGate.inspect())
    if (!counts.transport) counts.transport = await snapshot()""",
    )
    if strict:
        patch(
            "          !row.paired && stats.sentSizes.length === scope.index)",
            "          !row.paired && stats.sentSizes.length === scope.index && origin?.sent === scope.index &&\n"
            "          origin.frame >= profile.spans[1][0] && origin.frame < profile.spans[1][1])",
        )
    return files | {paths.PAIR: text.encode()}


def observations(raw, group, case):
    page = dict(raw)
    evidence = page.pop("origin")
    noticed = page.pop("noticed", False)
    clean = paths.observations(page, group, case)
    events = []
    require(
        type(noticed) is bool
        and evidence.keys() == {"toggle", "requests"}
        and evidence["toggle"] in {"enabled", "disabled", "absent"},
        "Unknown upload control",
    )
    for r in evidence["requests"]:
        require(
            {"start", "kind", "sent", "choices"}
            <= r.keys()
            <= {
                "start",
                "kind",
                "sent",
                "choices",
                "frame",
                "paired",
                "arrived",
                "status",
                "queued",
                "held",
                "released",
                "delivered",
                "index",
            }
            and r["kind"] in {"H086", "H091", "H067", "H080", "H070", "other", "H101"}
            and all(
                type(v) is int and 0 <= v <= (40000 if k == "frame" else 10000)
                for k, v in r.items()
                if k not in {"kind", "paired"}
            )
            and type(r.get("paired", False)) is bool,
            "Unexpected transport record",
        )
        route = "upload" if r["kind"] == "H101" else role(group, r["frame"])
        events.append(dict(r, role=route))
    return dict(clean, noticed=noticed, toggle=evidence["toggle"], requests=events)


def matches(case, page, host):
    reads = [r for r in page["requests"] if r["kind"] == "H086" and r["role"] == "directory"]
    return (
        paths.matches(case, page, host)
        and page["noticed"]
        and page["toggle"] == "enabled"
        and [r["sent"] for r in reads] == [0, 1]
        and reads[1].get("released", 0) > reads[1].get("held", 0) > 0
        and all(r.get("delivered") and r.get("status") == 200 and r["choices"] == 1 for r in reads)
    )


def driver(group, strict):
    return SimpleNamespace(
        fixtures=partial(fixtures, group, strict),
        readout=bound(paths.readout, observations=observations, matches=matches),
        __file__=__file__,
        BATCH=paths.BATCH,
        paired=paths.paired,
        CASES_018=CASES,
    )


def run(args):
    source(args.matrix.resolve(strict=True), args.group)
    args.cases = CASES
    args.view = "desktop"
    args.engine = "chromium"
    d = driver(args.group, args.strict)
    return bound(paths.run, fixtures=d.fixtures, readout=d.readout, __file__=__file__)(args)


if __name__ == "__main__":
    cli = replay.parser(__doc__)
    cli.add_argument("group", choices=("C", "D"))
    cli.add_argument("--strict", action="store_true")
    with replay.interruptible():
        raise SystemExit(run(cli.parse_args()))
