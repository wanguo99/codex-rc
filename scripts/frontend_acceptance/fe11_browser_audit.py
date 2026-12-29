"""Check the FE11 first-run record or audit six complete raw browser runs against it."""

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import subprocess

from case_assertions import case_lines, filename, groups
from ledger_sources import check_call
from fe11_history_replay import checksum, ordered
from matrix import HISTORY, ROOT, require
from run_browser import digest, log_digests

HERE = Path(__file__).resolve().parent
ARCHIVE = HERE.parents[1] / "docs/progress/frontend-fe11-first.jsonl"
SIGNATURE = "06a133b1e6cb5e32336d4f1378f5bc62800b5a7f98d2103dfbf7fb78e21e0742"
SECOND = ARCHIVE.with_name("frontend-fe11-second.jsonl")
SECOND_SIGNATURE = "4c3a541e5407d66e4734970f9b0977cc860f4af9d87544eb55503db4f5e341a6"
THIRD = ARCHIVE.with_name("frontend-fe11-third.jsonl")
FOURTH = ARCHIVE.with_name("frontend-fe11-fourth.jsonl")
FIFTH = ARCHIVE.with_name("frontend-fe11-fifth.jsonl")
SIXTH = ARCHIVE.with_name("frontend-fe11-sixth.jsonl")
SIGNATURES = {
    ARCHIVE: SIGNATURE,
    SECOND: SECOND_SIGNATURE,
    THIRD: "032aa902001b0ae8c495bc5980f2b253f398e3f897c8d83333f9a044104accc2",
    FOURTH: "db6d6b39a7160132fb134cf212fa6e1d8f7ff3c95b058bd11a8369998b6e47cd",
    FIFTH: "33294cc15e24d25168a16f2785e4c8f1d8a477bdf3c72a50ca01bf58eccb6c88",
    SIXTH: "6111b925fdd80de976969ecb2d0566ec60e4908bd4d384677651d77c98a866a9",
}
# In the six-suite order below, each digest pins the inputs reconstructed by
# fe11_browser.recipe at the time of the run. A later observer edit must not
# change interpretation of earlier runs. These are inputs, never results.
INPUTS = {
    "bef2b7d7": "be873d57c2dda1f2fdeb9cf0bd5cec9a6bd8fd4d1e4893636a4b4d0a4e377ba5",
    "34380fa0": "553aa7db60ee8a43455dfd3c7e4d009587f71dd73e3551d11edd89981a850ce1",
    "fc3d9bd1": "9559c5294a18d087e1b3684bfe302d53f611b28a24533ad5276290f9e10714cc",
    "6939a5d4": "450aba71a32ed80338f71969d9d77a63859de42fa4e5d6fa9a2d07d8a0654db5",
    "e6015c02": "0d02585dce48a45cc9204813f943b7eb0585a13aab7b2b8d78a25bb7a70b10e6",
    "0d716125": "2c5dcc83ed05f2c1a4aa254e329fef2e535bb04f97132153d5047a2311e48fcd",
}
FIELDS = ("snapshot", "adaptations", "cases", "probes", "tools", "tests", "frontend")
SUITES = ("history", "workspace")
ENGINES = ("chromium", "firefox", "webkit")
ADDED = {
    "W17-122/125 directory refusal during retry retires this target before recheck · removed=false",
    "W17-122/125 directory refusal during retry retires this target before recheck · removed=true",
    "MR06 retry preflight new-epoch at 375",
    "MR06 retry preflight new-epoch at 1280",
    "status: a secondary-only mobile selection wraps without losing permission or reset text",
}


def reference(path=ARCHIVE):
    """The checked-in red run is an observation, never accepted coverage."""
    text = path.read_text()
    require(checksum(text) == SIGNATURES.get(path, SIGNATURE), "Changed FE11 record")
    records = [json.loads(line) for line in text.splitlines()]
    runs = {}
    for suite in SUITES:
        for engine in ENGINES:
            batch = [r for r in records if r["suite"] == suite and r["engine"] == engine]
            summary, *details = batch
            exceptions = {r["title"]: r for r in details}
            counts = Counter(r["status"] for r in details)
            tap = summary["tap"]
            require(summary["record"] == "run" and len(details) == len(exceptions), "Duplicate result")
            require(tap["fail"] == counts["fail"] and tap["skipped"] == counts["skip"], "Exception count")
            require(tap["tests"] == tap["pass"] + len(details), "Invalid first-run totals")
            runs[suite, engine] = (summary, exceptions)
    return runs


def verify_titles(names, original, added):
    """Preserve the ordered old registry and require every reviewed addition exactly once."""
    require(names and len(names) == len(set(names)), "Repeated or missing TAP title")
    require(added <= set(names), "Missing new test")
    require(ordered([name for name in names if name not in added]) == original, "Unreviewed test list")


def registry(lab, meta):
    """Use the same explicit entry registry for parallel workers and the single npm entry."""
    if meta["suite"] == "history":
        folder = lab / "tests"
        files = sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*.test.mjs"))
    else:
        frontend = lab / "run/frontend"
        index = (frontend / "tests/workspace-domains.mjs").read_text()
        files = re.findall(r"^import '\./(workspace/[\w-]+\.mjs)'$", index, re.M)
        require(files and len(files) == index.count("import "), "Unexpected workspace registry")
        if meta["jobs"] == 1 and not meta["files"]:
            package = json.loads((frontend / "package.json").read_text())
            cmd = package["scripts"]["test:workspace:domains"]
            require(cmd == "node --test tests/workspace-domains.mjs", "Unexpected npm entry")
            prefix = [f"> {package['name']}@{package['version']} test:workspace:domains", "> " + cmd]
            return files, prefix
    require(files == meta["files"], "Incomplete registered modules")
    return files, []


def source_sites(lab, names, files):
    return json.loads(
        subprocess.check_output(
            ["node", str(HERE / "fe11_browser_titles.mjs"), str(lab.resolve())],
            cwd=ROOT,
            input=json.dumps({"names": names, "files": files}),
            text=True,
        )
    )


def frames(block):
    """Normalize the three lab trees, without publishing machine paths or exception messages."""
    paths = {
        "run/frontend/tests/": "frontend/tests/",
        "tests/": HISTORY,
        "tools/observe.mjs": "docs/web-feature-inventory/tools/observe.mjs",
        "tools/": "scripts/frontend_acceptance/",
    }
    for location in re.findall(r"/((?:run/frontend/tests|tests|tools)/[\w./-]+\.mjs:\d+:\d+)", block):
        require(".." not in location.split("/"), "Invalid source frame")
        for prefix, target in paths.items():
            if location.startswith(prefix):
                yield target + location[len(prefix) :]
                break


def failure(block, registration):
    locations = list(frames(block))
    require(locations and locations[0] == registration, "Failure at a different registration")
    meaningful = (p for p in locations[1:] if not re.search(r"/(?:observe|check|workbench|fixture)\.mjs:", p))
    error = re.search(r"^  name: '([\w.]+)'", block, re.M)
    return {"error": error[1] if error else "other", "stop": next(meaningful, None)}


def tap(text, npm_prefix=()):
    """Read flat node:test TAP. A skipped 'ok' is never a pass."""
    lines = text.splitlines()
    require(lines.count("TAP version 13") == 1, "Invalid TAP header")
    prefix = [line for line in lines[: lines.index("TAP version 13")] if line]
    require(not prefix or prefix == list(npm_prefix), "Unexpected TAP prefix")
    require(not re.search(r"^[ \t]+(?:# Subtest: |(?:not )?ok \d+ - )", text, re.M), "Nested test output")
    require(not any(s.lstrip().startswith("Bail out!") for s in lines), "Bailed-out test")
    starts = [i for i, line in enumerate(lines) if line.startswith("# Subtest: ")]
    results = [i for i, line in enumerate(lines) if re.match(r"^(?:not )?ok ", line)]
    require(starts and starts == [i - 1 for i in results], "Unpaired result")
    plan = [i for i, line in enumerate(lines) if line.startswith("1..")]
    require(plan == [len(lines) - 9] and lines[-9] == f"1..{len(starts)}", "Incomplete TAP plan")
    keys = ("tests", "suites", "pass", "fail", "cancelled", "skipped", "todo")
    totals = {}
    for key, line in zip(keys, lines[-8:-1], strict=True):
        match = re.fullmatch(r"# " + key + r" (\d+)", line)
        require(match, f"Missing TAP {key}")
        totals[key] = int(match[1])
    require(re.fullmatch(r"# duration_ms \d+(?:\.\d+)?", lines[-1]), "Incomplete TAP footer")
    rows = []
    for n, (i, end) in enumerate(zip(starts, starts[1:] + plan, strict=True), 1):
        title = lines[i][11:]
        parsed = re.fullmatch(rf"(not )?ok {n} - " + re.escape(title) + r"( # SKIP(?: .*)?)?", lines[i + 1])
        require(parsed and not (parsed[1] and parsed[2]), f"Unexpected result #{n}")
        block = lines[i:end]
        require("  ..." in block, f"Truncated test #{n}")
        status = "fail" if parsed[1] else "skip" if parsed[2] else "pass"
        row = {"no": n, "title": title, "status": status, "outputLine": i + 2}
        if status == "skip":
            row["skipReason"] = parsed[2][7:].strip()
        if status == "fail":
            row["block"] = "\n".join(block)
        rows.append(row)
    counts = Counter(r["status"] for r in rows)
    require(
        list(totals.values()) == [len(rows), 0, counts["pass"], counts["fail"], 0, counts["skip"], 0],
        "TAP totals changed",
    )
    return rows, totals


def fingerprint(meta):
    values = {key: meta[key] for key in FIELDS}
    return checksum(json.dumps(values, sort_keys=True, separators=(",", ":")))


def verify_inputs(inputs, frontend, revision):
    actual = []
    for suite in SUITES:
        for engine in ENGINES:
            meta = inputs[suite, engine][1]
            if revision is None:
                from fe11_browser import recipe

                expected = recipe(frontend.resolve(), True, suite == "history", engine)
                require(
                    meta["suite"] == suite and all(meta[k] == v for k, v in expected.items()),
                    "Unreviewed current inputs",
                )
            actual.append(fingerprint(meta))
    if revision is not None:
        require(checksum("\n".join(actual)) == INPUTS[revision], f"Changed {revision} inputs")


def observations(lab, history):
    # The pinned tools include the exact probes. Read their locations in the lab,
    # including the two W12-243 checks in timeline_sync, not a newer checkout.
    tools = lab / "tools"
    cases = set()
    if history:
        sites = {}
        for line in (lab / "cases.jsonl").read_text().splitlines():
            case = json.loads(line)
            group = case.get("group", "")
            require(isinstance(group, str) and group in groups(), "Unexpected case group")
            if group not in sites:
                lines = (tools / filename(group)).read_text().splitlines()
                sites[group] = case_lines(lines, group)
            n = case["line"]
            require(type(n) is int and case["id"] in sites[group].get(n, ()), "Invalid case site")
            cases.add(case["id"])
    conditions = set()
    lines = (tools / "condition-probes.mjs").read_text().splitlines()
    for line in (lab / "conditions.jsonl").read_text().splitlines():
        item = json.loads(line)
        require(re.fullmatch(r"W[0-9]{2}-[0-9]{3}", item["id"]), "Invalid condition")
        check_call(item["id"], "scripts/frontend_acceptance/condition-probes.mjs", lines, item["line"])
        conditions.add(item["id"])
    require(bool(cases) == history and conditions, "Missing detailed observations")
    return {"caseIds": len(cases), "conditionIds": len(conditions)}


def evidence(lab, meta, frontend):
    require(not (lab / "partial.json").exists(), "Partial replay")
    require(meta.get("exitCode") in (0, 1) and meta.get("seconds", 0) > 0, "Unfinished run")
    require(
        not any(meta.get(k) for k in ("priority", "owner", "match", "originalReviews", "engineOverride")),
        "Filtered run",
    )
    history = meta["suite"] == "history"
    require(meta["probes"] and bool(meta["cases"]) == history, "Missing probes")
    require(meta["snapshot"] == frontend == (lab / "snapshot").read_text(), "Original frontend changed")
    for key, folder in (
        ("frontend", "run/frontend"),
        ("source", "run/frontend/src"),
        ("assets", "run/frontend/dist"),
        ("tests", "tests"),
        ("tools", "tools"),
    ):
        require(digest(lab / folder) == meta[key], f"Changed {key}")
    logs = {"output.log", "assertions.jsonl", "conditions.jsonl", "observed.txt"}
    if history:
        logs.add("cases.jsonl")
    require(set(meta["logs"]) == logs and log_digests(lab) == meta["logs"], "Missing or changed log")
    hits = set()
    for line in (lab / "assertions.jsonl").read_text().splitlines():
        records = json.loads(line)
        require(records and all(type(v) is int and v > 0 for v in records.values()), "Invalid assertion hit")
        hits.update(records)
    require(hits and len(hits) == meta["assertionLines"], "Incomplete assertion counts")
    return observations(lab, history)


def compare(row, previous, added):
    """Describe the old stop without editing the actual TAP result."""
    row["previous"] = "new" if row["title"] in added else "pass"
    if previous:
        row["previous"] = previous["status"]
        row["previousNo"] = previous["no"]
        row["previousGroup"] = previous["group"]
        if row["status"] != "pass":
            row["sameStop"] = all(
                row.get(k) == previous.get(k)
                for k in ("registration", "status", "stop", "error", "skipReason")
            )


def inspect_run(lab, meta, prior, frontend, first):
    original, exceptions = prior
    extra = evidence(lab, meta, frontend)
    files, prefix = registry(lab, meta)
    require(ordered(files) == original["filesSha256"], "Changed module registry")
    rows, totals = tap((lab / "output.log").read_text(), prefix)
    require(meta["exitCode"] == int(bool(totals["fail"])), "Exit status mismatch")
    names = [r["title"] for r in rows]
    added = ADDED if not first and meta["suite"] == "workspace" else set()
    verify_titles(names, original["titlesSha256"], added)
    sites = source_sites(lab, names, files)
    for row, site in zip(rows, sites, strict=True):
        row.update(site, suite=meta["suite"], engine=meta["engine"])
        if row["status"] == "fail":
            row.update(failure(row.pop("block"), row["registration"]))
        previous = exceptions.get(row["title"])
        if first:
            require((row["status"] != "pass") == bool(previous), "Unexpected first result")
            if previous:
                require(
                    all(
                        row.get(k) == v
                        for k, v in previous.items()
                        if k not in ("record", "group", "related")
                    ),
                    "Changed first stop",
                )
        compare(row, previous, added)
    keys = (
        "suite",
        "engine",
        "jobs",
        "node",
        "source",
        "assets",
        "snapshot",
        "frontend",
        "tests",
        "tools",
        "logs",
        "exitCode",
        "seconds",
        "assertionLines",
    )
    summary = {k: meta[k] for k in keys}
    summary.update(
        extra,
        originalDigest=digest(lab / "original"),
        manifestSha256=checksum((lab / "run.json").read_text()),
        files=len(files),
        filesSha256=ordered(files),
        tap=totals,
        titlesSha256=ordered(names),
        locationsSha256=ordered([s["source"] + " " + s["registration"] for s in sites]),
    )
    require(summary["originalDigest"] == original["originalDigest"], "Changed API or event contract")
    if first:
        require(
            {"record": "run", "revision": original["revision"], **summary} == original, "Changed first run"
        )
    return summary, rows


def write(path, rows):
    with path.open("x") as output:
        for row in rows:
            print(json.dumps(row, ensure_ascii=False, separators=(",", ":")), file=output)


def publish(out, runs, cases):
    out.mkdir(parents=True)
    write(out / "runs.jsonl", runs)
    write(out / "cases.jsonl", cases)
    write(out / "changes.jsonl", [r for r in cases if r["status"] != "pass" or r["previous"] != "pass"])
    if any(r["status"] != "pass" for r in cases):
        raise SystemExit("Nonpassing tests remain. See changes.jsonl.")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("labs", nargs="*", type=Path, help="Six complete run_browser.py lab directories")
    which = cli.add_mutually_exclusive_group()
    which.add_argument(
        "--first",
        action="store_true",
        help="Check frozen bef2b7d7 inputs and results (default inputs are 34380fa0)",
    )
    for name, path in (
        ("second", SECOND),
        ("third", THIRD),
        ("fourth", FOURTH),
        ("fifth", FIFTH),
        ("sixth", SIXTH),
    ):
        which.add_argument(
            f"--{name}", action="store_const", const=path, dest="frozen", help=f"Check {path.name}"
        )
    which.add_argument(
        "--current",
        action="store_true",
        help="Reconstruct inputs with the current runner for a new probe version",
    )
    cli.add_argument("--frontend", type=Path, help="Original built frontend used for all six labs")
    cli.add_argument("--out", type=Path, help="New directory for the local per-title audit")
    args = cli.parse_args()
    stored = reference()
    if not (args.labs or args.first or args.frozen or args.current or args.frontend or args.out):
        for records in map(reference, SIGNATURES):
            for run, _ in records.values():
                print(run["revision"][:8], run["suite"], run["engine"], run["tap"])
        print("Original failures and skips remain recorded.")
        return
    if len(args.labs) != len(stored) or not args.frontend or not args.out:
        cli.error("Supply six labs, --frontend and --out")
    inputs = {}
    for lab in args.labs:
        meta = json.loads((lab / "run.json").read_text())
        key = (meta["suite"], meta["engine"])
        require(key not in inputs and key in stored, "Duplicate or unexpected engine/suite")
        inputs[key] = (lab, meta)
    snapshot = digest(args.frontend)
    source = digest(args.frontend / "src")
    assets = digest(args.frontend / "dist")
    runs = []
    cases = []
    frozen = None if args.current or args.first else reference(args.frozen or SECOND)
    revisions = {s["revision"][:8] for s, _ in (frozen or stored).values()}
    require(len(revisions) == 1, "Mixed frozen revisions")
    verify_inputs(inputs, args.frontend, None if args.current else revisions.pop())
    for key, prior in stored.items():
        lab, meta = inputs[key]
        require((meta["source"], meta["assets"]) == (source, assets), "Mixed sources or assets")
        run, rows = inspect_run(lab, meta, prior, snapshot, args.first)
        if frozen:
            saved, exceptions = frozen[key]
            require({"record": "run", "revision": saved["revision"], **run} == saved, "Changed run")
            require(
                [{"record": "exception", **r} for r in rows if r["status"] != "pass"]
                == list(exceptions.values()),
                "Changed nonpassing outcomes",
            )
        print(*key, run["tap"])
        runs.append(run)
        cases.extend(rows)
    require(len({r["frontend"] for r in runs}) == 1, "Mixed adapted frontend")
    for suite in SUITES:
        require(len({r["titlesSha256"] for r in runs if r["suite"] == suite}) == 1, "Mixed title order")
    publish(args.out, runs, cases)


if __name__ == "__main__":
    main()
