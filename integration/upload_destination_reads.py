"""Separate same-tick H086 + operations requests from picker observations, 010 B Firefox touch."""

import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

from batch import ROOT, require
from scripts.build.common import digest, read
import upload_destination as base
from upload_destination_extra import replace, SOURCES
import upload_destination_results as direct

HERE = base.HERE
JS = HERE / "upload_destination_reads.mjs"
SOURCE = base.PUBLIC / "upload-destination.json"
FIRST = "870f3283622eb8fd875219ee9794dd4407c48b8eb9f76cda1c74026dd7f67710"
PILOT = SOURCE.with_name("upload-destination-pilot.json")
PILOT_SHA = "4236633abae03123a497edd3898873f8fb6258e1e53e0bd8d86a1aa16f6d4e56"
CASES = {"first": "late", "stable": "stable", "standalone": "late"}
FLAGS = {"paired", "startedPaused", "received", "queued", "queuedCompanion", "held"}


def projected(kind):
    """Keep the original first-response experiment and the restricted timing control distinct."""
    require(kind in CASES and all(digest(HERE / k) == SOURCES[k] for k in base.FIXTURES), "Review fixtures")
    name = f"upload_destination_reads_{kind}_pair"
    source = (HERE / base.FIXTURES[1]).read_text()
    source = replace(
        source,
        "function observe(late) {",
        "function observe(late) {\n" + JS.read_text() + "\n  const checks = watchReads()",
    )
    source = replace(source, "const stats = {", "const stats = {\n    provenance: checks.counters,")
    source = replace(
        source,
        "    const response = await read(...args)",
        """    const {row, companion} = checks.begin(args, !!scope, paused)
    const response = await read(...args)
    if (row) row.received = response.ok""",
    )
    source = replace(
        source,
        "      stats.queuedReads++",
        """      if (row) row.queued = true
      if (companion) companion.queuedCompanion = true
      stats.queuedReads++""",
    )
    filter_ = (
        ' && row && ["change","after"].includes(row.phase) && !row.paired' if kind == "standalone" else ""
    )
    source = replace(
        source,
        "      if (arm && original) {",
        f"""      if (arm && original{filter_}) {{
        if (row) row.held = true""",
    )
    py = replace((HERE / base.FIXTURES[0]).read_text(), base.FIXTURES[1], name + ".mjs")
    return {name + ".py": py.encode(), name + ".mjs": source.encode()}


def original():
    require(digest(SOURCE) == FIRST, "Review first and repeat")
    data = read(SOURCE)
    direct.validate(data)
    for i in (1, 3):
        failure = data["attempts"][i]["B-firefox-touch-late"]
        require(failure["reason"] == "timeout" and failure["line"] == 255, "Changed failure")
    return {k: data[k] for k in ("number", "freeze", "matrix", "pins", "tools", "groups")}


def binding():
    require(digest(PILOT) == PILOT_SHA, "Keep the original fixture errors")
    pilot = read(PILOT)
    require(pilot["source"]["first"] == FIRST, "Wrong original browser evidence")
    for kind in CASES:
        row = pilot["attempts"][kind]
        require(
            row["exit"] == 1
            and not row["checks"]
            and row["line"] == 34
            and row["failed"] == "INT.destination.original"
            and row["host"]["steps"] == 1
            and not row["host"]["verified"],
            "Initial fixture error needs review",
        )
        for name, body in projected(kind).items():
            require(
                pilot["source"]["projected"][name.replace("_pair.", ".")]
                == sha256(body.replace(b"_pair.mjs", b".mjs") if name.endswith(".py") else body).hexdigest(),
                "Only the diagnostic filenames should change",
            )
    return dict(
        first=FIRST,
        pilot=PILOT_SHA,
        tools={p.name: digest(p) for p in (Path(__file__), JS, HERE / "upload_destination_extra.py")},
        projected={k: sha256(v).hexdigest() for kind in CASES for k, v in projected(kind).items()},
    )


PROFILES = {k: ("B", "firefox", "touch", case) for k, case in CASES.items()}


def execute(args, profiles=PROFILES, inputs=binding, project=projected):
    os.umask(0o077)
    require(os.geteuid() and sys.prefix != sys.base_prefix and __debug__, "Use the unprivileged venv")
    matrix, browsers = args.matrix.resolve(strict=True), args.browsers.resolve(strict=True)
    folder = args.folder.absolute()
    require(
        folder == folder.resolve()
        and not any(folder.is_relative_to(p) for p in (ROOT, matrix, browsers, Path(sys.prefix)))
        and folder.parent.stat().st_uid == os.geteuid()
        and not folder.parent.stat().st_mode & 0o077,
        "Use new private storage",
    )
    targets, source = base.bind(matrix)
    require(source == original(), "Different asset or service inputs")
    lock = inputs()
    folder.mkdir(mode=0o700)
    with (folder / "source.json").open("x") as out:
        print(json.dumps(lock, sort_keys=True), file=out)
    failed = False
    with TemporaryDirectory(dir=folder) as temp, (folder / "outcomes.jsonl").open("x") as ledger:
        for group in dict.fromkeys(v[0] for v in profiles.values()):
            private = Path(temp) / group
            private.mkdir(mode=0o700)
            src = base.stage(private, targets[group], matrix, browsers, group)
            for kind, (g, engine, view, case) in profiles.items():
                if g != group:
                    continue
                scripts = Path("scripts/frontend_acceptance")
                files = project(kind)
                for key, body in files.items():
                    with (src / scripts / key).open("xb") as f:
                        f.write(body)
                    require(digest(src / scripts / key) == lock["projected"][key], "Changed diagnostic")
                (probe,) = [k for k in files if k.endswith(".py")]
                require(re.fullmatch("[a-z0-9_]+_pair.py", probe), "Missing registry source suffix")
                label = "-".join((g, engine, view, "stable"))
                _, cmd = base.invocation(src, source, label)
                require(
                    cmd[4:7] == [str(scripts / base.FIXTURES[0]), g, "stable"]
                    and cmd[7:] == (["--narrow"] if view == "touch" else []),
                    "Unexpected profile",
                )
                cmd[4:7] = [str(scripts / probe), g, case]
                result = base.run_browser(src, browsers, folder, engine, kind, cmd)
                entry = dict(label=kind, exit=result.returncode, log=digest(folder / (kind + ".log")))
                print(json.dumps(entry, sort_keys=True), file=ledger, flush=True)
                print(kind, result.returncode, flush=True)
                failed |= result.returncode != 0
    require(inputs() == lock and original() == source, "Changed diagnostic")
    return int(failed)


def counts(proof, stats, kind):
    require(
        proof.keys() == {"choices", "reads"}
        and type(proof["choices"]) is int
        and proof["choices"] == 1
        and isinstance(proof["reads"], list)
        and proof["reads"],
        "Wrong chooser scope",
    )
    rows = proof["reads"]
    for row in rows:
        require(
            row.keys() == FLAGS | {"phase"}
            and row["phase"] in ("before", "picker", "change", "after")
            and all(type(row[f]) is bool for f in FLAGS)
            and (not row["queuedCompanion"] or row["paired"])
            and (not row["held"] or row["received"] and not row["queued"]),
            "Unverified read class",
        )
        if kind == "standalone" and row["held"]:
            require(not row["paired"] and row["phase"] in ("change", "after"), "Held unrelated control")
    require(
        sum(d["held"] for d in rows) == stats["held"]
        and sum(d["queued"] + d["queuedCompanion"] for d in rows) <= stats["queuedReads"],
        "Wrong response counts",
    )


def inspect(kind, summary):
    require(
        kind in CASES
        and re.fullmatch("[0-9a-f]{64}", summary["log"])
        and type(summary["exit"]) is int
        and -127 <= summary["exit"] <= 255,
        "Bad profile",
    )
    case = CASES[kind]
    checks = summary["checks"]
    require(checks == list(direct.CHECKS)[: len(checks)], "Different check order")
    source = projected(kind)[f"upload_destination_reads_{kind}_pair.mjs"].decode().splitlines()
    result = "unobserved"
    fields = {"checks", "exit", "log", "result", "reads", "host"}
    if summary["exit"]:
        require(
            summary.keys() == fields | {"line", "reason", "partial"}
            and summary["reason"] == "timeout"
            and type(summary["line"]) is int
            and 0 < summary["line"] <= len(source)
            and source[summary["line"] - 1].strip()
            in (
                "await note.waitFor()",
                "await page.waitForFunction(() => window.destinationGate.stats.held === 1)",
            ),
            "Review changed diagnostic failure",
        )
        direct.native(summary["host"], "B", case)
        direct.verify_partial(summary["partial"])
        stats = summary["partial"]
    else:
        require(
            summary.keys() == fields | {"page", "browser"}
            and checks == list(direct.CHECKS)
            and summary["browser"] == direct.ENGINES["firefox"],
            "Missing proven observer",
        )
        result = direct.verdict("B", case, summary["page"], summary["host"])
        stats = summary["page"]["transport"]
    counts(summary["reads"], stats, kind)
    require(summary["result"] == result, "Wrong semantic outcome")


def fields(kind, entry, path, served, profile, project):
    group, engine, view, _ = profile
    require(path.resolve() == path and digest(path) == entry["log"], "Missing raw observation")
    lines = path.read_text().splitlines()
    (report,) = [json.loads(s) for s in lines if s.startswith("{") and s.endswith("}")]
    (host,) = [json.loads(s[12:]) for s in lines if s.startswith("DESTINATION ")]
    require(
        report["backend"] == ("python" if group in "AB" else "rust")
        and report["engine"] == engine
        and report.get("browserVersion") in (None, direct.ENGINES[engine])
        and all(report[k] == v for k, v in served.items())
        and not report.get("serviceChecks"),
        "Wrong service, Web or browser",
    )
    files = project(kind)
    (script,) = [name for name in files if name.endswith(".mjs")]
    source = files[script].decode().splitlines()
    for item in report["checks"]:
        step = item["id"]
        if step == "FE3.account.scope":
            ref = "registry_fixture.mjs:75"
        else:
            (line,) = [i for i, statement in enumerate(source) if statement.strip() == f"'{step}',"]
            require(source[line - 1].strip() == "check(", "Changed step location")
            ref = f"{script}:{line}"
        require(
            item["check"] == "scripts/frontend_acceptance/" + ref
            and item["input"] == ("touch" if view == "touch" else "mouse")
            and item["viewport"]
            == (dict(width=390, height=844) if view == "touch" else dict(width=1360, height=840)),
            "Wrong diagnostic location",
        )
    return report, host


def load(kind, entry, path, served):
    report, host = fields(kind, entry, path, served, PROFILES[kind], projected)
    scope = report["checks"][0]["scope"]
    rows = scope["transport"].pop("provenance")
    case = CASES[kind]
    row = dict(
        log=entry["log"],
        exit=entry["exit"],
        checks=[c["id"] for c in report["checks"]],
        host=host,
        reads=rows,
    )
    if entry["exit"]:
        row.update(
            reason=report["kind"],
            line=report["line"],
            result="unobserved",
            partial=direct.partial_counts(scope, "B", case),
        )
    else:
        require(
            not report.get("failed") and "boundary" not in report and "rejected" not in report,
            "Incomplete observation",
        )
        row.update(
            page=scope, browser=report["browserVersion"], result=direct.verdict("B", case, scope, host)
        )
    inspect(kind, row)
    return row


def review(args, profiles=PROFILES, inputs=binding, decode=load, validate=inspect, reference=SOURCE):
    source = original()
    if args.check:
        data = read(args.check)
    else:
        folder = args.folder.absolute()
        ledger = folder / "outcomes.jsonl"
        require(
            folder.resolve() == folder and not folder.is_relative_to(ROOT) and ledger.resolve() == ledger,
            "Unexpected evidence location",
        )
        rows = {}
        for kind, raw in zip(profiles, ledger.read_text().splitlines(), strict=True):
            entry = json.loads(raw)
            require(entry["label"] == kind, "Wrong input order")
            rows[kind] = decode(
                kind, entry, folder / (kind + ".log"), source["groups"][profiles[kind][0]]["served"]
            )
        data = dict(
            source=read(folder / "source.json"),
            attempts=rows,
            ledger=digest(ledger),
            startedUtc=datetime.fromtimestamp(
                (folder / "source.json").stat().st_mtime, timezone.utc
            ).isoformat(),
            completedUtc=datetime.fromtimestamp(ledger.stat().st_mtime, timezone.utc).isoformat(),
        )
    require(
        data.keys() == {"source", "attempts", "ledger", "startedUtc", "completedUtc"}
        and data["source"] == inputs()
        and data["attempts"].keys() == profiles.keys()
        and datetime.fromisoformat(data["completedUtc"])
        > datetime.fromisoformat(data["startedUtc"])
        > datetime.fromisoformat(
            read(reference)["history" if reference == SOURCE else "attempts"][-1]["endUtc"]
        ),
        "Mixed diagnostic and original inputs",
    )
    history = []
    for key in profiles:
        row = data["attempts"][key]
        validate(key, row)
        history.append(json.dumps(dict(label=key, exit=row["exit"], log=row["log"]), sort_keys=True) + "\n")
    require(data["ledger"] == sha256("".join(history).encode()).hexdigest(), "Changed outcomes")
    if args.publish:
        require(not args.check, "Use original observations")
        with args.publish.open("x") as out:
            print(json.dumps(data, sort_keys=True, indent=2), file=out)
    for key, row in data["attempts"].items():
        print(key, row["result"])
    return 0


def arguments(description):
    p = argparse.ArgumentParser(description=description, allow_abbrev=False)
    commands = p.add_subparsers(dest="action", required=True)
    run = commands.add_parser("run")
    run.add_argument("matrix", type=Path)
    run.add_argument("folder", type=Path)
    run.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    check = commands.add_parser("review")
    inputs = check.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--folder", type=Path)
    inputs.add_argument("--check", type=Path)
    check.add_argument("--publish", type=Path)
    return p.parse_args()


if __name__ == "__main__":
    args = arguments(__doc__)
    raise SystemExit(execute(args) if args.action == "run" else review(args))
