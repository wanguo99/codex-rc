"""Verify FE13 browser receipts against their designated candidate and preserve every red run."""

from collections import Counter
from hashlib import sha256
import json
import re
import subprocess

from fe11_browser import check_selection, completed, recipe
from fe11_browser_audit import failure, registry, tap
from fe11_non_tap import driver_source
from hits import read_run
from matrix import HISTORY, ROOT, require
from run_browser import digest, filter_cases, log_digests, workspace_entries

ENGINES = ("chromium", "firefox", "webkit")
BROWSER = ("history", "workspace")
SUITES = {
    *BROWSER,
    "browser",
    "operations",
    "domain",
    "accessibility",
    "session-list",
    "interactions",
    "auth-coordinator",
    "recovery",
    "runtime",
    "http",
    "review",
    "timeline",
    "conversation",
    "tasks",
    "task-review",
    "usage",
    "landscape",
    "auth-baseline",
    "assets",
    "history-window",
    "login",
    "receipts",
    "delta",
}
OUTCOMES = {"seconds", "exitCode", "assertionLines", "logs"}


def fingerprint(meta):
    """Complete immutable runner specification, including engine, test selection and applied probes."""
    source = {k: v for k, v in meta.items() if k not in OUTCOMES}
    return sha256(json.dumps(source, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def command(meta):
    args = ["browser", "--suite", meta["suite"], "--jobs", str(meta["jobs"])]
    for field in ("cases", "priority", "probes"):
        if meta[field]:
            args.append("--conditions" if field == "probes" else "--" + field)
    for field in ("match", "owner"):
        if meta[field]:
            args.extend(["--" + field, meta[field]])
    return args


def selection(run, meta, rows):
    """Check the full registry, or recompute the exact requested subset. A subset stays a subset."""
    suite = meta["suite"]
    filtered = bool(meta["match"] or meta["priority"] or meta["owner"])
    if suite not in BROWSER:
        require(not filtered and not meta["files"] and not meta["cases"], "Unexpected file selection")
        return [], False
    if not filtered:
        return registry(run, meta)[0], False
    if suite == "history":
        base = run / "tests"
        files = sorted(base.rglob("*.test.mjs"))
    else:
        base = run / "run/frontend/tests"
        files = [base / name for name in registry(run, dict(meta, files=[], jobs=1))[0]]
    if meta["priority"] or meta["owner"]:
        refs = filter_cases(rows, meta["owner"], meta["priority"])
        files = (
            workspace_entries(files, base, refs)
            if suite == "workspace"
            else [f for f in files if HISTORY + f.relative_to(base).as_posix() in refs]
        )
    if meta["match"]:
        files = [p for p in files if any(q in p.name for q in meta["match"].split(","))]
    names = [p.relative_to(base).as_posix() for p in files]
    require(names and names == meta["files"], "Different filtered selection")
    return names, True


def registrations(run, names, files):
    # Use the original parser with this lab's installed TypeScript, independent of either checkout's node_modules.
    tool = ROOT / "scripts/frontend_acceptance/fe11_browser_titles.mjs"
    return json.loads(
        subprocess.check_output(
            ["node", str(tool), str(run)],
            cwd=run / "run",
            input=json.dumps({"names": names, "files": files}),
            text=True,
        )
    )


def npm_prefix(run, meta):
    suite = meta["suite"]
    if suite in {"history", "delta", "history-window"} or meta["files"]:
        return []
    pkg = json.loads((run / "run/frontend/package.json").read_bytes())
    task = "test:" + ("workspace:domains" if suite == "workspace" else suite)
    require(task in pkg["scripts"], "Unknown package task")
    return [f"> {pkg['name']}@{pkg['version']} {task}", "> " + pkg["scripts"][task]]


# A frozen A-side history transformation injected await into a synchronous
# callback. Node 22 reports this as one failed file using its argv ordinal,
# not the global test number. Never infer results for its unregistered tests.
MODULE = "proof-late-sync.test.mjs"
MODULE_SOURCE = "925e2b11c7352c871ca92e57977bdf00a0b0d5b908237775c3d34e67d21da68f"
COMPILER_STACK = "8a58ad40ca92ecfdaa22bed23940c8f9d93b3965ec8032957aef33a33ac8858c"


def module_failure(run, meta, files, text):
    if meta["suite"] != "history" or MODULE not in files:
        return text, None
    source = run / "tests" / MODULE
    title = f"# Subtest: {source}"
    known = sha256(source.read_bytes()).hexdigest() == MODULE_SOURCE
    if not known and title not in text:
        return text, None
    require(
        known
        and source.resolve() == source
        and files.count(MODULE) == 1
        and meta["node"] == "v22.23.5"
        and meta["exitCode"] == 1
        and meta["cases"]
        and meta["probes"],
        "Unexpected history compiler failure",
    )
    lines = text.splitlines()
    head = f"# {source.as_uri()}:321"
    require(lines.count(title) == lines.count(head) == 1, "Missing or repeated module failure")
    at = lines.index(title)
    start = lines.index(head)
    ordinal = files.index(MODULE) + 1
    require(
        at == start + 14
        and at + 12 <= len(lines)
        and lines[start + 1 : start + 4]
        == [
            "#   ]); await detail_early_proof.newTask(event,fire,flush,poll,due)",
            "#       ^^^^^",
            "# SyntaxError: Unexpected reserved word",
        ]
        and sha256("\n".join(lines[start + 4 : at - 1]).encode()).hexdigest() == COMPILER_STACK
        and lines[at - 1] == "# Node.js " + meta["node"]
        and lines[at + 1 : at + 3] == [f"not ok {ordinal} - {source}", "  ---"]
        and re.fullmatch(r"  duration_ms: \d+(?:\.\d+)?", lines[at + 3])
        and lines[at + 4 : at + 12]
        == [
            "  type: 'test'",
            f"  location: '{source}:1:1'",
            "  failureType: 'testCodeFailure'",
            "  exitCode: 1",
            "  signal: ~",
            "  error: 'test failed'",
            "  code: 'ERR_TEST_FAILURE'",
            "  ...",
        ],
        "Different module failure trace",
    )
    # Project this one validated pair to a stable, path-free TAP title.
    # Keep both ordinals and every result, plan and original output line.
    number = sum(line.startswith("# Subtest: ") for line in lines[: at + 1])
    lines[at] = "# Subtest: " + HISTORY + MODULE
    lines[at + 1] = f"not ok {number} - " + HISTORY + MODULE
    return "\n".join(lines), (number, ordinal)


def result_sites(run, files, titles, module):
    if not module:
        return registrations(run, titles, files) if files else [None] * len(titles)
    number, ordinal = module
    # Verify all ordinary TAP registrations, including every other entry.
    other = files[: ordinal - 1] + files[ordinal:]
    sites = registrations(run, titles[: number - 1] + titles[number:], other)
    require(
        [s["entry"] for s in sites] == sorted((s["entry"] for s in sites), key=files.index)
        and set(s["entry"] for s in sites[: number - 1]) == set(files[: ordinal - 1])
        and set(s["entry"] for s in sites[number - 1 :]) == set(files[ordinal:]),
        "Misplaced module failure",
    )
    location = HISTORY + MODULE + ":321:7"
    sites.insert(
        number - 1, dict(entry=MODULE, source=location, stop=location, error="SyntaxError", moduleNo=ordinal)
    )
    return sites


def accessibility(run, meta, text, group):
    """Match the exact ordered surveys and controls of each frozen web tree."""
    require(group in ("A", "B"), "Unknown accessibility group")
    tests = run / "run/frontend/tests"
    controls = tests / "workspace/accessible-controls.mjs"
    driver = tests / "workspace-accessibility.mjs"
    expected = "keyboardChoices spaceChoices panelApprovalFocus".split()
    surveys = (
        "desktop-login desktop-session-list desktop-connections desktop-session-chat "
        "mobile-viewport-chat mobile-chat-uncovered desktop-chat-uncovered desktop-chat-dark "
        "mobile-chat-dark mobile-async-question"
    ).split()
    if group == "A":
        # The mainline approval focus fix did not add panelSummaryFocus.
        versions = {
            "c9fe944a4dd92ebae364eb4c8e91951a22ab8f190b5340f62ddaaa7ef3909fa9",
            "fe692c2d1191c3db064b91c10f9f589858c6d96dc8d41e827bacc0bd7e5b16f8",
        }
        script = "1d3a93fe45ebbe74e4b9931e8f6cb69be93fcba8469ab03b1fc25781445e2bef"
    else:
        versions = {"4fd4d396836635a066e08cd58acf142f1c5be13c54b5c48c8237b93b34e8e5ba"}
        script = "50761ab73ff45f846687eff353d2f0ed4c34df8e33846f67f688091be6c26bc1"
        expected.append("panelSummaryFocus")
        surveys.extend(("mobile-navigation-drawer", "mobile-settings", "mobile-session-menu"))
    expected.extend(
        "terminalAndStatus historySearch delayedSettings unavailableHistorySearch narrowScan".split()
    )
    require(
        sha256(driver.read_bytes()).hexdigest() == script
        and sha256(controls.read_bytes()).hexdigest() in versions,
        "Review accessibility drivers",
    )
    lines = [line for line in text.splitlines() if line]
    require(lines[:2] == npm_prefix(run, meta), "Different accessibility command")
    markers = ["Verified " + name for name in expected]
    require(lines[2 + len(surveys) :] == markers, "Incomplete accessibility controls")
    for name, line in zip(surveys, lines[2 : 2 + len(surveys)], strict=True):
        row = json.loads(line)
        require(
            isinstance(row, dict)
            and row.get("name") == name
            and type(row.get("passes")) is int
            and row["passes"] > 0
            and row.get("violations") == []
            and isinstance(row.get("incomplete"), list),
            "Incomplete accessibility survey",
        )
    return {"markers": len(markers), "surveys": len(surveys)}


def outcomes(run, meta, files, counts=(), *, group=None):
    text = (run / "output.log").read_text()
    projected, module = module_failure(run, meta, files, text)
    if module:
        require(
            not any(k.startswith(HISTORY + MODULE + ":") for k in counts), "Unregistered module assertion"
        )
    elif meta["suite"] == "accessibility":
        if meta["exitCode"]:
            return {"state": "failed"}
        return {"state": "complete", **accessibility(run, meta, text, group)}
    elif "TAP version 13" not in text:
        if meta["exitCode"]:
            return {"state": "failed"}
        return {"state": "complete", **completed(meta, run)}
    tests, totals = tap(projected, npm_prefix(run, meta))
    require(meta["exitCode"] == int(bool(totals["fail"])), "Exit status differs from TAP")
    titles = [row["title"] for row in tests]
    sites = result_sites(run, files, titles, module)
    exceptions = []
    for test, site in zip(tests, sites, strict=True):
        if test["status"] == "pass":
            continue
        result = {k: test[k] for k in ("no", "title", "status", "outputLine")}
        if site:
            result.update(site)
            if "moduleNo" in site:
                require(test["status"] == "fail", "Unfailed module")
            elif test["status"] == "fail":
                result.update(failure(test["block"], site["registration"]))
        exceptions.append(result)
    state = "failed" if totals["fail"] else "skipped" if totals["skipped"] else "complete"
    if state == "complete":
        require(completed(meta, run)["tests"] == len(tests), "Incomplete TAP")
    return dict(
        state=state,
        totals=totals,
        exceptions=exceptions,
        titlesSha256=sha256(json.dumps(titles, ensure_ascii=False).encode()).hexdigest(),
    )


def counters(run, meta):
    if meta["exitCode"] == 0 and (run / "assertions.jsonl").is_file():
        return read_run(run)[1]
    counts = Counter()
    for key, folder in (
        ("frontend", "run/frontend"),
        ("source", "run/frontend/src"),
        ("assets", "run/frontend/dist"),
        ("tests", "tests"),
        ("tools", "tools"),
    ):
        require(meta[key] == digest(run / folder), f"Changed {key}")
    require(meta["logs"] == log_digests(run), "Incomplete or modified observations")
    if "assertions.jsonl" in meta["logs"]:
        for line in (run / "assertions.jsonl").read_bytes().splitlines():
            row = json.loads(line)
            require(row and all(type(n) is int and n > 0 for n in row.values()), "Invalid assertion counter")
            counts.update(row)
    require(len(counts) == meta["assertionLines"], "Incomplete assertion counts")
    return counts


def inspect_run(lab, run, rows, source):
    require(
        run.parent == lab / ".local" and run.resolve() == run and re.fullmatch(r"fe-[\w-]+", run.name),
        "Expected a private browser run under this lab",
    )
    raw = run / "run.json"
    require(
        raw.is_file() and not raw.is_symlink() and not (run / "partial.json").exists(),
        "Missing full manifest",
    )
    meta = json.loads(raw.read_bytes())
    suite = meta["suite"]
    require(suite in SUITES and run.name.startswith("fe-" + suite + "-"), "Invalid suite")
    require(meta["engine"] in ENGINES and meta["engineOverride"] is False, "Unknown engine")
    require(re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", meta["node"]), "Unexpected Node version")
    require(not meta.get("originalReviews"), "Diagnostic historical expectations")
    require(
        type(meta.get("exitCode")) is int
        and meta["seconds"] > 0
        and type(meta["jobs"]) is int
        and meta["jobs"] > 0,
        "Unfinished browser run",
    )
    require(all(not (run / name).is_symlink() for name in meta["logs"]), "Linked observations")
    require((run / "snapshot").read_text() == meta["snapshot"], "Changed stamp")
    expected = recipe(lab / "frontend", bool(meta["probes"]), bool(meta["cases"]), meta["engine"])
    require(all(meta[k] == v for k, v in expected.items()), "Runner inputs differ from the candidate")
    for name in ("api-v2.json", "events-v2.json"):
        require(
            (run / "original/docs" / name).read_bytes() == (lab / "docs" / name).read_bytes(),
            "Wrong API snapshot",
        )
    counts = counters(run, meta)
    files, filtered = selection(run, meta, rows)
    diagnostic = suite == "history" and not (meta["cases"] and meta["probes"])
    if not diagnostic:
        check_selection(meta, run, counts)
    info = dict(
        run=run.name,
        suite=suite,
        engine=meta["engine"],
        node=meta["node"],
        filtered=filtered,
        args=command(meta),
        inputSha256=fingerprint(meta),
        sha256=sha256(raw.read_bytes()).hexdigest(),
        logs=meta["logs"],
        exitCode=meta["exitCode"],
        seconds=meta["seconds"],
        assertionLines=len(counts),
    )
    if suite in {"login", "receipts"}:
        info["driver"] = driver_source(run, source["checkout"], suite)
    info.update(outcomes(run, meta, files, counts, group=source.get("group")))
    if diagnostic:
        info["diagnostic"] = "history requires --cases and --conditions"
    # An aggregate counter cannot attribute a passing assertion to a particular failing or skipped test.
    info["eligible"] = info["state"] == "complete" and not diagnostic and bool(counts)
    return info, (meta, counts)


def link_replays(runs, pairs):
    for parent, child in pairs:
        require(parent in runs and child in runs and parent != child, "Unknown replay pair")
        earlier, later = runs[parent], runs[child]
        require(
            earlier["state"] != "complete" and "replayOf" not in later, "Expected one red or skipped parent"
        )
        require(
            earlier["inputSha256"] == later["inputSha256"]
            and earlier.get("titlesSha256") == later.get("titlesSha256"),
            "Replayed a different selection",
        )
        require(earlier["sha256"] != later["sha256"], "Duplicate run")
        predecessor = parent
        while "replayOf" in runs[predecessor]:
            predecessor = runs[predecessor]["replayOf"]
            require(predecessor != child, "Replay cycle")
        later["replayOf"] = parent
