"""023 B H091. Recheck the 021 decision and run the pinned late-response controls separately."""

import argparse
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from batch import FE, ROOT, git, require
from browser_shutdown import stage
from candidate_controls import bound
import decision_021_pending as surfaces
from goal_flows import replace_once
from message_states import unique
import pending_022 as prior
from preflight_probe_report import exact
from priority_018_web import outcome
from replay import FIELDS
from scripts.build.artifacts import manifest
from scripts.build.common import digest
from web_lab import run_browser

PINS = ROOT / "integration/batches/023.json"
LOCK = "1d49eeb2ecb2b722dcbef20207900e481128938a1acd65b0217b21c9886e24f9"
BATCH = "9c1010a622fe47028f65f421caf1ce2a"
OLD = "else await panel.getByRole('alert').filter({hasText:'暂时无法读取此连接的 Codex 数据。'}).waitFor()"
NEW = OLD.replace("暂时无法读取此连接的 Codex 数据。", "暂时无法作答，请重新核验。")
FILES = {
    "original": "workspace/interaction-denial.mjs",
    "late-directory": "workspace/interaction-denial.mjs",
    "unavailable": "workspace/interaction-unavailable.mjs",
    "stream": "fe13/interaction-stream-sibling.test.mjs",
    "poll": "interaction-poll.mjs",
    "state": "interaction-state.mjs",
}
SUITES = {
    "original": prior.decision.old.SUITES["original"],
    "late-directory": [
        "W18-712 a pre-denial directory cannot reinstate the row before reauthorization · " + s
        for s in ("403", "404")
    ],
    "unavailable": [
        "INT-069 H091 unavailable · " + " · ".join(k)
        for k in product(("desktop", "phone"), ("inline", "dock"), ("approval", "question"))
    ],
    "stream": [
        "W18-643/660/821 adding a sibling preserves an earlier draft · withdrawn " + d
        for d in ("inline", "dock")
    ]
    + ["INT-069 a preview stays read-only after manual verification · " + d for d in ("inline", "dock")],
    "poll": [
        "INT-069 H091 failure cancels a queued answer until an explicit new decision",
        "INT-069 a late successful read cannot restore cards after a failed preflight",
    ],
    "state": [
        "INT-069 only H091 503 withdraws pending content · " + k
        for k in ("body", "journal first", "journal only", "denied first")
    ],
}
check_tap = bound(outcome, SUITES=SUITES)


def inputs(_):
    return surfaces.inputs(list(surfaces.CASES)) + [
        ("B", name, "node", "source")
        if name in ("poll", "state")
        else ("B", name, "chromium", "desktop" if name in ("stream", "late-directory") else "mixed")
        for name in SUITES
    ]


def probes():
    require(
        digest(Path(surfaces.__file__)) == "58231e2c9b92f5fbe5ec0d51764ca60b2e9b1b5b54d10bba6609f1f512864610"
        and digest(Path(prior.__file__))
        == "6dcea8e850620fc1df49071026b1f56673d89ea7ca8a5097782c018a83545a2a",
        "Review previous probes",
    )
    original = surfaces.scripts()
    require(original["approval"] == prior.scripts()["control"], "Changed approval input")
    return {
        k + "-" + status: replace_once(body.decode(), OLD, NEW).encode() if status == "503" else body
        for k, body in original.items()
        for status in surfaces.CASES[k]
    }


def source(matrix):
    reread = bound(
        prior.source,
        PINS=PINS,
        PIN_SHA=LOCK,
        BATCH=BATCH,
        __file__=__file__,
        FILES=prior.FILES + tuple("tests/" + f for f in FILES.values()),
    )
    target, meta = reread(matrix, "B")
    require(meta["fixtures"]["tests/" + FILES["original"]] == prior.decision.old.SHA, "Changed W18-712")
    previous = "38ecc4950eab6535b32dc677f878af149e02fbf4"
    require(
        not git(
            ROOT,
            "diff",
            "--name-only",
            previous,
            meta["pins"][FE],
            "--",
            *["rust-frontend/tests/" + p for p in FILES.values()],
        ),
        "Review frontend fixtures",
    )
    meta["controls"] = {k: sha256(v).hexdigest() for k, v in probes().items()}
    meta["helpers"] = {
        k: digest(Path(__file__).with_name(k))
        for k in ("decision_021_pending.py", "pending_022.py", "browser_shutdown.py", "web_lab.py")
    }
    return target, meta


def chronology(text):
    events = [
        json.loads(s, object_pairs_hook=unique) for s in re.findall(r'^# (\{"outcome":.+)$', text, re.M)
    ]
    require(len(events) == 2, "Missing stale-response controls")
    for inline, event in zip((True, False), events, strict=True):
        require(
            set(event) == {"outcome", "inline", "ms", "reappeared", "lagReads", "detailReads", "writes"}
            and event["outcome"] == "withdrawn"
            and event["inline"] is inline
            and event["reappeared"] is False
            and all(type(event[k]) is int and event[k] >= 0 for k in ("ms", "lagReads", "writes"))
            and event["writes"] == 0
            and event["lagReads"] > 0
            and type(event["detailReads"]) is list
            and event["detailReads"][:1] == ["lag"]
            and "current" in event["detailReads"]
            and set(event["detailReads"]) <= {"lag", "current"},
            "Unexpected late-response evidence",
        )
    return events


def parse(name, text, code):
    require(type(code) is int and code in (0, 1), "Unexpected exit")
    if name in SUITES:
        require(re.findall(r"^1\.\.(\d+)$", text, re.M) == [str(len(SUITES[name]))], "Missing TAP plan")
        counts = check_tap(name, text, code)
        result = dict(tap=counts, state="failed" if code else "passed")
        if name == "stream" and not code:
            result["chronology"] = chronology(text)
        return result
    kind, status = name.split("-")
    require(status in surfaces.CASES[kind], "Unexpected input")
    fields = prior.parse(status, text, code)
    for row in fields["observations"]:
        require(len(dict(row["reads"])) == len(row["reads"]), "Duplicate H091 response")
        if row["step"] == "complete":
            expected = [[1, 200], [2, int(status)], [3, 200]]
            if kind != "popup":
                expected.append([4, 200])
            row["sameSequence"] = row["reads"] == expected and row["failed"] == 2 and row["recovered"] == 3
            if not row["sameSequence"] and not code:
                fields["state"] = "review"
        if kind == "question":
            detail = row["detail"]
            for old, new in (("command", "prompt"), ("reason", "firstChoice")):
                if old in detail:
                    detail[new] = detail.pop(old)
    return fields


def receipt(folder, name, code, meta):
    log = folder / (name + ".log")
    require(log.resolve() == log, "Linked log")
    script = meta["fixtures"]["tests/" + FILES[name]] if name in FILES else meta["controls"][name]
    text = log.read_text()
    try:
        fields = parse(name, text, code)
    except (ValueError, KeyError, TypeError):
        fields = dict(state="invalid-report")
    if code:
        fields["lines"] = [int(s) for s in re.findall(r"\.mjs:(\d+):\d+\)", text)]
    return dict(fields, exit=code, script=script, log=digest(log))


def execute(matrix, folder, browsers, journal):
    target, meta = source(matrix)
    journal.data.update(meta)
    journal.phase = "prepare"
    journal.save("running")
    with TemporaryDirectory(dir=folder) as tmp:
        src = stage(Path(tmp), target, matrix, meta["pins"])
        root = src / "rust-frontend"
        require(all(digest(root / f) == sha for f, sha in meta["fixtures"].items()), "Changed fixture")
        web = meta["groups"]["B"]["frontendSha256"]
        tests = root / "tests"
        paths = {k: tests / f for k, f in FILES.items()}
        for name, body in probes().items():
            path = tests / "workspace" / ("h091-" + name + ".mjs")
            with path.open("xb") as stream:
                stream.write(body)
            paths[name] = path
        for key in journal.keys:
            _, name, _, _ = key
            journal.phase = "probe"
            journal.emit(key, "started")
            require(manifest(root / "dist")["sha256"] == web, "Changed 023 Web")
            titles = SUITES[name] if name in FILES else prior.decision.SUITES[name.split("-")[1]]
            pattern = "^(?:" + "|".join(map(re.escape, titles)) + ")$"
            command = [
                "node",
                "--test",
                "--test-concurrency=1",
                "--test-reporter=tap",
                "--test-name-pattern=" + pattern,
                str(paths[name]),
            ]
            code = run_browser(src, browsers, folder, "chromium", name, command).returncode
            fields = receipt(folder, name, code, meta)
            journal.emit(key, **fields)
            print(name, fields["state"], flush=True)
        require(manifest(root / "dist")["sha256"] == web, "Changed 023 Web")


def export(matrix, folder):
    _, meta = source(matrix)
    run, ledger = folder / "run.json", folder / "attempts.jsonl"
    require(run.resolve() == run and ledger.resolve() == ledger, "Linked journal")
    data = json.loads(run.read_text(), object_pairs_hook=unique)
    attempt = data["attempt"]
    require(re.fullmatch("[0-9a-f]{32}", attempt), "Wrong attempt")
    records = iter(json.loads(line, object_pairs_hook=unique) for line in ledger.read_bytes().splitlines())
    keys = inputs(None)
    rows = []
    for key in keys:
        label = dict(zip(FIELDS, key, strict=True))
        header = dict(label, attempt=attempt, phase="probe")
        exact(next(records, None), dict(header, state="started"), "Missing start")
        end = next(records, {})
        fields = receipt(folder, label["case"], end.get("exit"), meta)
        exact(end, dict(header, **fields), "Changed result")
        rows.append(dict(label, **fields))
    state = "finished" if all(r["state"] == "passed" for r in rows) else "failed"
    require(next(records, None) is None, "Extra input")
    exact(data, dict(meta, attempt=attempt, phase="complete", state=state, inputs=keys), "Mixed candidate")
    return dict(meta, attempt=attempt, state=state, source=digest(run), journal=digest(ledger), rows=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    matrix = args.matrix.resolve(strict=True)
    folder = args.folder.absolute()
    if not args.verify:
        run = bound(prior.decision.web.run, inputs=inputs, execute=execute)
        run(matrix, folder, (Path.home() / ".cache/ms-playwright").resolve(strict=True), ["chromium"])
    report = export(matrix, folder)
    if args.verify:
        path = ROOT / "docs/acceptance/023/pending.json"
        exact(json.loads(path.read_text(), object_pairs_hook=unique), report, "Changed archive")
    else:
        with (folder / "pending.json").open("x") as out:
            print(json.dumps(report, sort_keys=True, indent=2, allow_nan=False), file=out)
    raise SystemExit(int(report["state"] != "finished"))
