"""Re-run the five 023 B H091 pairs with a self-identifying fixture and explicit subscription snapshots."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from batch import ROOT, require
from candidate_controls import bound
from goal_flows import replace_once
from message_states import unique
import pending_023 as first
from preflight_probe_report import exact
from scripts.build.common import digest

DOC = ROOT / "docs/acceptance/023"
ORIGINAL = "21d3190cbdc63b78d17fe0e7a7b1dd7599404e139ae24914efb2be5fad392356"
ARCHIVE = "4f393126a7ff64aa39cff30d7292bcb08d6e47b1973b8e41c2979261f1b97154"
MARKER = """
import { readFileSync } from 'node:fs'
import { createHash } from 'node:crypto'
const file = new URL(import.meta.url)
const proof = {
  file: file.pathname.split('/').at(-1),
  script: createHash('sha256').update(readFileSync(file)).digest('hex'),
}
function selection(ctx, versions) {
  const event = ctx.liveSelection
  if (event?.type !== 'transcript.subscribe' || !Number.isSafeInteger(event.subscription))
    return ['missing', 0]
  const scope = event.scope
  const current = scope?.target === 'west' && scope.threadId === 'shared' && scope.epoch === versions.west.epoch
  return [scope === null ? 'empty' : current ? 'selected' : 'other', event.subscription]
}
"""


def inputs(_):
    return first.surfaces.inputs(list(first.surfaces.CASES))


def probes():
    require(digest(Path(first.__file__)) == ORIGINAL and digest(DOC / "pending.json") == ARCHIVE, "First run")
    adapted = {}
    for name, body in first.probes().items():
        text = replace_once(body.decode(), "for (const status of", MARKER + "\nfor (const status of")
        text = replace_once(text, "const observed = {}", "const observed = {}, frames = []")
        for anchor in ("info.step='armed'", "info.snapshot = {", "info.step='east'"):
            text = replace_once(text, anchor, "frames.push(selection(controls, versions))\n        " + anchor)
        log = "console.log('DETAIL '"
        text = replace_once(
            text,
            log,
            "console.log('BOUND ' + JSON.stringify({...proof,status,mobile,frames}))\n        " + log,
        )
        adapted[name] = text.encode()
    return adapted


def source(matrix):
    target, meta = first.source(matrix)
    original = json.loads((DOC / "pending.json").read_bytes(), object_pairs_hook=unique)
    for key, value in meta.items():
        exact(original[key], value, "Different B or original fixtures")
    meta["first"] = dict(archive=ARCHIVE, runner=ORIGINAL, controls=meta["controls"])
    meta["controls"] = {k: sha256(v).hexdigest() for k, v in probes().items()}
    meta["runner"] = digest(Path(__file__))
    return target, meta


def check_frames(frames, status):
    require(
        isinstance(frames, list)
        and len(frames) <= 3
        and all(
            isinstance(f, list)
            and len(f) == 2
            and f[0] in ("missing", "empty", "selected", "other")
            and type(f[1]) is int
            and f[1] >= 0
            for f in frames
        ),
        "Unexpected subscription",
    )
    if len(frames) != 3 or frames[0][0] != "selected" or not frames[0][1]:
        return False
    if status == 404:
        return (
            frames[1][0] == "empty"
            and frames[2][0] == "selected"
            and frames[0][1] < frames[1][1] < frames[2][1]
        )
    return frames[1][0] == "selected" and frames[1][1] > 0


def parse(name, text, code, meta):
    pairs = re.findall(r"^# (BOUND|DETAIL|H091) (.+)$", text, re.M)
    require([k for k, _ in pairs] == ["BOUND", "DETAIL", "H091"] * 2, "Missing or repeated input marker")
    status = int(name.split("-")[1])
    frames = []
    for phone, (_, raw) in zip((False, True), pairs[::3], strict=True):
        record = json.loads(raw, object_pairs_hook=unique)
        frames.append(record.pop("frames"))
        exact(
            record,
            dict(file=f"h091-{name}.mjs", script=meta["controls"][name], status=status, mobile=phone),
            "Mismatched process input",
        )
    fields = first.parse(name, text, code)
    for row, samples in zip(fields["observations"], frames, strict=True):
        valid = check_frames(samples, status)
        row.update(subscriptions=samples, subscriptionMatch=valid)
        if not valid and fields["state"] == "passed":
            fields["state"] = "difference"
    return fields


def receipt(folder, name, code, meta):
    require(type(code) is int, "Unexpected process status")
    return bound(first.receipt, parse=lambda n, text, rc: parse(n, text, rc, meta))(folder, name, code, meta)


def reject_swaps(folder, meta):
    rejected = []
    for target, other in (("approval-404", "question-404"), ("question-404", "approval-404")):
        text = (folder / (other + ".log")).read_text()
        require(first.parse(target, text, 0)["state"] == "passed", "Not the original ambiguity")
        try:
            parse(target, text, 0, meta)
        except ValueError as error:
            if str(error) != "Mismatched process input":
                raise
            rejected.append(dict(expected=target, actual=other))
        else:
            raise ValueError("Accepted a swapped 404 process")
    return rejected


execute = bound(first.execute, source=source, probes=probes, receipt=receipt)
run = bound(first.prior.decision.web.run, inputs=inputs, execute=execute)


def export(matrix, folder):
    result = bound(first.export, source=source, inputs=inputs, receipt=receipt)(matrix, folder)
    if result["state"] == "finished":
        result["rejectedSwaps"] = reject_swaps(folder, result)
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("folder", type=Path)
    cli.add_argument("--verify", action="store_true")
    args = cli.parse_args()
    matrix = args.matrix.resolve(strict=True)
    folder = args.folder.absolute()
    if not args.verify:
        run(matrix, folder, (Path.home() / ".cache/ms-playwright").resolve(strict=True), ["chromium"])
    result = export(matrix, folder)
    name = "pending-bound.json"
    if args.verify:
        exact(json.loads((DOC / name).read_bytes(), object_pairs_hook=unique), result, "Different proof")
    else:
        with (folder / name).open("x") as stream:
            print(json.dumps(result, sort_keys=True, indent=2, allow_nan=False), file=stream)
    raise SystemExit(int(result["state"] != "finished"))
