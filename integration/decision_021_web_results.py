"""Verify 021 B TAP logs and every journal entry before publishing a compact summary."""

import argparse
import json
from pathlib import Path
import re

from batch import require
import decision_021_web as lab
from evidence import checked_group, context
from message_states import unique
from preflight_probe_report import exact
from replay import FIELDS
from scripts.build.common import digest
from upload_controls_recheck import roster


def roster_order(log):
    """Use the prior seven-case verifier and separately bind the new E04 negative control."""
    blocks = log.split("# Subtest: ")
    require(len(blocks) == 9 and "# H045" not in blocks[0], "Unexpected H045 output")
    replies = []
    cancelled = []
    for title, part in zip(lab.SUITES["062"], blocks[1:], strict=True):
        require(part.startswith(title + "\n"), "Unexpected H045 order")
        lines = re.findall(r"^# H045 (\[.*\])$", part, re.M)
        require(len(lines) == 1, "Unbound H045 response")
        replies.append(json.loads(lines[0], object_pairs_hook=unique))
        failures = re.findall(r"^# H045 failed request numbers (\[.*\])$", part, re.M)
        require(
            len(failures) <= 1 and len(re.findall(r"^# H045", part, re.M)) == 1 + len(failures),
            "Ambiguous H045 failures",
        )
        ids = json.loads(failures[0]) if failures else []
        require(type(ids) is list and all(type(i) is int and i > 0 for i in ids), "Invalid H045 failure IDs")
        require(len(ids) == len(set(ids)), "Repeated failed H045 request")
        cancelled.append(ids)
    prior = roster("\n".join("# H045 " + json.dumps(r) for i, r in enumerate(replies) if i != 6))
    lifecycle = []
    for entries, (manage, restricted) in zip(
        replies[:3], [(True, True), (True, False), (False, False)], strict=True
    ):
        found = [r for r in entries if r.get("selected") or r.get("held")]
        require(len(found) == 1, "Missing or duplicated lifecycle H045")
        number = found[0]["request"]
        require(type(number) is int and number > 0, "Unbound lifecycle request")
        exact(
            found[0],
            dict(request=number, status=200, selected=True, manage=manage, restricted=restricted),
            "Incorrect lifecycle H045",
        )
        lifecycle.append(number)
    require(not any(r.get("held") or r.get("selected") for r in replies[3]), "Unexpected logout H045")
    selected = [r for r in replies[6] if r.get("selected")]
    require(len(selected) == 1 and not selected[0].get("held"), "Wrong epoch response")
    current = selected[0]["request"]
    require(
        type(current) is int and cancelled[6] and current > min(cancelled[6]) and current not in cancelled[6],
        "Missing earlier abort",
    )
    exact(
        selected[0],
        dict(request=current, status=200, manage=True, restricted=False, selected=True),
        "Wrong new epoch observation",
    )
    require(
        cancelled[7] and prior["missing"][0]["request"] < max(cancelled[7]), "Missing new-read cancellation"
    )
    return dict(
        prior, lifecycle=lifecycle, epoch=current, earlierFailures=cancelled[6], missingFailures=cancelled[7]
    )


def runtime(values):
    require(
        set(values) == {"node", "playwright", "browserManifest"}
        and re.fullmatch(r"v\d+\.\d+\.\d+", values["node"])
        and re.fullmatch(r"\d+\.\d+\.\d+", values["playwright"]),
        "Unknown runtime",
    )
    engines = values["browserManifest"]
    require(
        set(engines) == set(lab.ENGINES)
        and all(
            re.fullmatch(r"\d+", revision) and re.fullmatch(r"\d+(?:\.\d+){1,3}", version)
            for revision, version in engines.values()
        ),
        "Unexpected browser versions",
    )
    return values


def collect(folder, binding):
    source = folder / "run.json"
    ledger = folder / "attempts.jsonl"
    require(source == source.resolve() and ledger == ledger.resolve(), "Linked journal")
    raw = json.loads(source.read_bytes(), object_pairs_hook=unique)
    attempt = raw["attempt"]
    require(re.fullmatch("[a-f0-9]{32}", attempt), "Wrong attempt")
    for k, v in binding.items():
        exact(raw[k], v, "Changed run field " + k)
    keys = [tuple(r) for r in raw["inputs"]]
    valid = set(lab.inputs(lab.ENGINES, lab.SCRIPTS))
    require(keys and len(set(keys)) == len(keys) and set(keys) <= valid, "Unexpected scenario")
    stages = iter(json.loads(r, object_pairs_hook=unique) for r in ledger.read_bytes().splitlines())
    rows = []
    for key in keys:
        _, name, engine, mode = key
        first = next(stages, None)
        require(first, "Missing journal entry")
        expected = dict(zip(FIELDS, key, strict=True), attempt=attempt)
        if first["state"] == "not-run":
            require(first["phase"] in ("prepare", "domain", "mock"), "Unknown preparation failure")
            exact(first, dict(expected, state="not-run", phase=first["phase"]), "Changed skipped input")
            rows.append(first)
            continue
        expected["phase"] = mode
        exact(first, dict(expected, state="started"), "Missing start")
        end = next(stages, {})
        if end.get("state") in ("interrupted", "tool-error"):
            exact(end, dict(expected, state=end["state"]), "Unexpected aborted state")
            rows.append(end)
            continue
        values = lab.observation(folder, name, engine, end.get("exit"))
        exact(end, dict(expected, **values), "Changed TAP or ledger")
        if name == "062" and end["state"] == "passed":
            end["H045"] = roster_order((folder / (name + "-" + engine + ".log")).read_text())
        rows.append(end)
    require(next(stages, None) is None, "Undeclared input")
    clean = all(r["state"] == "passed" for r in rows)
    if any("exit" in r for r in rows):
        require("runtime" in raw, "Missing runtime")
    if clean:
        require(raw["phase"] == "complete" and "exception" not in raw, "Incomplete runner")
    require(raw["state"] in (("finished",) if clean else ("failed", "interrupted")), "Wrong final state")
    result = dict(
        attempt=attempt, state=raw["state"], journal=digest(ledger), source=digest(source), rows=rows
    )
    if "runtime" in raw:
        result["runtime"] = runtime(raw["runtime"])
    if "exception" in raw:
        require(re.fullmatch("[a-zA-Z]{1,32}", raw["exception"]), "Unexpected exception")
        result["exception"] = raw["exception"]
    if (folder / "prepare.log").is_file():
        result["preparation"] = digest(folder / "prepare.log")
    return result


def export(matrix, folders):
    pins, tree, files = lab.sources()
    source = context(matrix, pins)
    require(source[0]["batch"] == lab.BATCH, "Wrong 021 matrix")
    _, proof = checked_group(matrix, source, "B")
    binding = dict(
        pins=pins,
        batch=lab.BATCH,
        product=lab.PRODUCT,
        tree=tree,
        files=files,
        serviceStarted=False,
        runner=digest(Path(lab.__file__)),
        groups={"B": {k: proof[k] for k in ("run", "frontendSha256", "binarySha256")}},
    )
    runs = [collect(folder, binding) for folder in folders]
    require(runs and len({r["attempt"] for r in runs}) == len(runs), "Duplicate attempt")
    require(
        {tuple(r[k] for k in FIELDS) for a in runs for r in a["rows"]}
        == set(lab.inputs(lab.ENGINES, lab.SCRIPTS)),
        "Incomplete scope",
    )
    return dict(
        binding,
        reader=digest(Path(__file__)),
        versions=digest(matrix / "versions.json"),
        cases=lab.SUITES,
        scripts=lab.SCRIPTS,
        runs=runs,
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("folders", type=Path, nargs="+")
    args = cli.parse_args()
    result = export(args.matrix.resolve(strict=True), [d.absolute() for d in args.folders])
    with args.output.open("x") as out:
        print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False), file=out)
