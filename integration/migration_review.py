"""Recompute stage 09 from the public 007 migration receipts only. No service invocation."""

import argparse
from datetime import datetime, timedelta
from hashlib import sha256
from itertools import product
import json
import re

from batch import BE, ROOT, require
import batch_integrity
import inheritance_lab
import migration_review_lab as extra
import offline_checks
import personal_lab
import preference_retention
import reconcile_state
import restore_triggers_lab as triggers
import rollback_lab
from rollback_results import COUNTS, PRE_BOUNDARY, STATUSES, VIEWS
from scripts.build.common import digest
from verify_matrix import checked

FOLDER = ROOT / "docs/acceptance/007"
TOOLS = ROOT / "integration"
INPUTS = (
    "recovery-AC",
    "recovery-BD",
    "restore-triggers",
    "inheritance/report",
    "personal",
    "reconcile-state",
    "migration-offline",
    "migration/extra",
    "preference-retention",
    "batch-integrity",
    "service-C",
    "service-D",
    "channels-C",
    "channels-D",
)
BROWSERS = {"chromium": "158.0.8127.18", "firefox": "159.0", "webkit": "27.2"}


def encoded(obj, indent=None):
    return (json.dumps(obj, indent=indent, sort_keys=True, allow_nan=False) + "\n").encode()


def same(value, expected):
    require(encoded(value) == encoded(expected), "Changed migration evidence")


def proof(matrix, groups, *, web=False):
    fields = ["run", "binarySha256"] + (["frontendSha256"] if web else [])
    return {g: {k: matrix["groups"][g][k] for k in fields} for g in groups}


def first_attempts(matrix, pair, report):
    records = report.copy()
    rows = records.pop("results")
    repeats = records.pop("boundaryRechecks", [])
    same(
        records,
        dict(
            web=pair,
            batch=matrix["batch"],
            sourceProgram=matrix["groups"]["A"]["run"],
            source=COUNTS,
            imported=COUNTS | dict(web_sessions=0),
            rollback=COUNTS,
            independentInstances=True,
            unchangedAuthority=True,
            pendingConverted=2,
            profileRevisions=[0, 1, 2],
            testedStates=STATUSES,
            defaultPolicy="legacy",
            priorVerification=True,
            manualDisconnect=False,
        ),
    )
    runs = {g: matrix["groups"][g]["run"] for g in "A" + pair}
    modes = [(pair[0], "auto"), (pair[1], "auto"), (pair[1], "manual"), (pair[1], "restart")]
    remaining = set(product(modes, BROWSERS, VIEWS))
    totals = {
        f"{g}-{mode}": dict(cases=0, passed=0, authAttempts=0, replays=0, responses=0) for g, mode in modes
    }
    require(len(repeats) == (5 if pair == "AC" else 0), "Wrong boundary recheck count")
    for i, row in enumerate([*rows, *repeats]):
        key = (row["group"], row["mode"]), row["engine"], row["view"]
        (g, mode), engine, view = key
        recheck = i >= len(rows)
        boundary = (("A", "auto"), "webkit", "touch")
        if recheck:
            require(key == boundary, "Not a boundary recheck")
        else:
            require(key in remaining, "Duplicate or unexpected browser observation")
            remaining.remove(key)
        offline = g == pair[1] and mode == "auto"
        guard = key == boundary and not recheck
        expected = dict(
            runs=runs,
            group=g,
            mode=mode,
            engine=engine,
            view=view,
            browser=BROWSERS[engine],
            state="offline" if offline else "online",
            passed=not (offline or guard),
            checks=[] if offline else PRE_BOUNDARY + (["FE3.account.scope"] * (0 if guard else 2)),
            browserLine=133 if offline else 35 if guard else 0,
            responses=0 if offline else 2,
            authAttempts=0 if offline else 1,
            replays=0 if offline else 1,
        )
        if guard:
            expected.update(failure="FE3.account.scope")
        if mode == "restart" and row["replays"] == 2:
            expected.update(replays=2)
        same(row, expected)
        if not recheck:
            total = totals[f"{g}-{mode}"]
            total["cases"] += 1
            for field in ("passed", "authAttempts", "replays", "responses"):
                total[field] += row[field]
    require(not remaining, "Missing browser observations")
    return totals, len(repeats)


def restoration(matrix, pins, source):
    data = source.copy()
    rows = data.pop("results")
    same(
        data,
        dict(
            batch=matrix["batch"],
            programs=proof(matrix, "CD", web=True),
            main=pins["main"],
            rust=pins[BE],
            helpers=triggers.REVIEWED,
            probe=triggers.PROBE_SHA,
            limitsMs=dict(pong=6000, quiet=400, settle=5000),
        ),
    )
    require(digest(TOOLS / triggers.PROBE) == triggers.PROBE_SHA, "Changed trigger probe")
    result = {}
    for row, (group, case) in zip(rows, product("CD", triggers.CASES), strict=True):
        body = row.copy()
        require(re.fullmatch("[0-9a-f]{64}", body.pop("log")), "Bad observation log")
        same([body.pop("group"), body.pop("exit")], [group, int(case == "imported")])
        observed = triggers.parse(case, row["exit"], b"OBSERVED " + encoded(body))
        steps = observed["stages"]
        require(set(steps) == {"H020", "extraE00", "restartE00"}, "Need all independent triggers")
        order = [steps[s] for s in ("H020", "extraE00", "restartE00")]
        if case == "imported":
            require(
                all(
                    s["state"] == "offline"
                    and s["timedOut"]
                    and s["waitMs"] >= 5000
                    and not s["error"]
                    and s["attempts"] == s["dials"] == s["initialized"] == 0
                    and s["epoch"] == "none"
                    for s in order
                ),
                "Review changed automatic recovery",
            )
            require(
                all(observed[s]["target_recovery"] == 0 for s in ("original", "initial", "middle", "final")),
                "Unexpected imported recovery state",
            )
        attempts = [observed[s]["connection_attempts"] for s in ("initial", "middle", "final")]
        same(attempts, [1, 1, 1] if case == "imported" else [1, 2, 3])
        result[f"{group}-{case}"] = dict(
            passed=observed["passed"], storedAttempts=attempts, dials=[s["dials"] for s in order]
        )
    return result


def inheritance(matrix, source):
    data = source.copy()
    rows = data.pop("results")
    scripts = {name: digest(TOOLS / name) for name in ("inheritance_probe.py", "rollback_probe.py")}
    same(data, dict(batch=matrix["batch"], programs=proof(matrix, "ACD"), scripts=scripts))
    result = {}
    for g, row in zip("CD", rows, strict=True):
        require(re.fullmatch("[0-9a-f]{64}", row["log"]), "Bad log")
        same(row, dict(inheritance_lab.expected(g), exit=0, log=row["log"]))
        result[g] = dict(
            phases=[s["phase"] for s in row["phases"]],
            devices=sum(s["devices"] for s in row["phases"]),
            order=[s["orderAfter"] for s in row["phases"]],
            reading=[s["readingAfter"] for s in row["phases"]],
            goalReads=[s["goalReads"] for s in row["phases"]],
            preserved={k: [row[t][k] for t in ("source", "imported", "rollback")] for k in row["source"]},
        )
    return result


def authority(matrix, base, bundle):
    body, trials = bundle["report"], bundle["trials"]
    same(
        body,
        dict(
            base,
            programs=proof(matrix, "ACD"),
            driver=digest(TOOLS / "reconcile_state.py"),
            results={g: dict(exit=0, passed=True, observations=reconcile_state.expected()) for g in "CD"},
        ),
    )
    require(set(trials) == {"first", "repeat"}, "Need distinct authority observations")
    stamps = []
    for label in ("first", "repeat"):
        trial = trials[label]
        require(trial["sha256"] == sha256(encoded(body, indent=2)).hexdigest(), "Wrong authority receipt")
        stamps.append(datetime.fromisoformat(trial["completedUtc"]))
    require(
        all(t.utcoffset() == timedelta(0) for t in stamps) and stamps[0] < stamps[1],
        "Invalid authority recheck order",
    )
    return {
        g: result["observations"]["reconcile"]["apply"]["changes"] for g, result in body["results"].items()
    }


def personal(matrix, base, source):
    data = source.copy()
    rows = data.pop("cases")
    same(data, base)
    result = {}
    for row, (g, case) in zip(rows, product("CD", personal_lab.CASES), strict=True):
        body = {
            k: v
            for k, v in row.items()
            if k not in {"group", "case", "exit", "passed", "binary", "run", "log"}
        }
        personal_lab.safe_record(case, body)
        program = matrix["groups"][g]
        same(
            row,
            dict(
                body,
                group=g,
                case=case,
                passed=True,
                exit=0,
                log=sha256(encoded(body)).hexdigest(),
                binary=program["binarySha256"],
                run=program["run"],
            ),
        )
        if case == "copy":
            result[g] = dict(
                tables=len(body["rows"]), rows=sum(body["rows"].values()), sessions=body["sessions"]
            )
        if case == "interrupt":
            result[g]["stagingLeft"] = body["stagingLeft"]
    return result


def offline(matrix, base, source, *, supplement):
    data = source.copy()
    rows = data.pop("results")
    header = dict(base, programs=proof(matrix, "CD"), driver=extra.HELPER_SHA)
    if supplement:
        header.update(probe=extra.PROBE_SHA, fixtures=offline_checks.FIXTURE_SHA)
    same(data, header)
    cases = extra.CASES if supplement else tuple(offline_checks.CASES)
    for row, (g, case) in zip(rows, product("CD", cases), strict=True):
        body = {k: v for k, v in row.items() if k not in {"group", "exit", "passed", "log"}}
        if supplement:
            same(body, extra.expected(case))
        else:
            offline_checks.receipt(case, encoded(body))
        same(row, dict(body, group=g, passed=True, exit=0, log=sha256(encoded(body)).hexdigest()))
    return rows


def versions(rows):
    result = {}
    for group in "CD":
        records = {row["case"]: row for row in rows if row["group"] == group}
        checks = {
            str(c["sourceSchema"]): c["refusalExit"] for k, c in records.items() if k.startswith("check")
        }
        same(checks, dict.fromkeys(("21", "22", "23", "24", "25"), 1))
        result[group] = dict(
            ordinaryCheckExit=checks,
            pairedImportSchema={
                k: r["controlSchema"]
                for k, r in records.items()
                if k.startswith("check") and "controlSchema" in r
            },
            prepare24CorruptPersonalExit=records["prepare24"]["refusalExit"],
            missing24Exit=records["missing"]["refusals"],
            recovery24={
                k: dict(
                    exit=r["failedExit"],
                    remainingStages=r["privateStagesLeft"],
                    restoredSchema=r["restoredSchema"],
                    receipts=r["restoredReceipts"],
                    backupIncludesPersonal=r["restoredPersonal"],
                    retryIncludesPersonal=r["retryPersonal"],
                    retryAuthorization=r["retryAuthorization"],
                )
                for k, r in records.items()
                if k in ("readonly", "interrupted")
            },
        )
    return result


def reference_units(matrix, pins):
    """007 produced a byte-identical Python table. Only the physical TSV is shared."""
    parent = ROOT / "docs/comparison"
    path = parent / "007/units/summary.json"
    proof = checked(path)
    table = parent / "001/units/python.tsv"
    same([proof["batch"], proof["main"], proof["sha256"]], [matrix["batch"], pins["main"], digest(table)])
    same(proof["inputs"], {f"engineering-{g}.json": digest(FOLDER / f"engineering-{g}.json") for g in "ABCD"})
    selected = {f"U{i:04d}" for i in (264, 265, 267, 288, 630, 632, 684, *range(506, 512), *range(764, 775))}
    rows = [line.split("\t") for line in table.read_text().splitlines()[1:]]
    hits = [r[0] for r in rows if r[0] in selected and r[4] == "通过"]
    same(hits, sorted(selected))
    return dict(summary=digest(path), table=proof["sha256"], passed=hits)


def independent_states(matrix, pins, reports):
    """Keep new-install preferences and same-program recovery separate from migration."""
    result = {g: {} for g in "ABCD"}
    programs = proof(matrix, "ABCD", web=True)
    for name in ("batch-integrity", "preference-retention"):
        source = reports[name].copy()
        integrity = name == "batch-integrity"
        names = ["batch_integrity", "batch_integrity_probe", "models_probe", "rollback_probe"]
        if not integrity:
            names += ["preference_retention", "preference_retention_probe"]
        header = dict(
            batch=matrix["batch"],
            number="007",
            pins=pins,
            matrix=offline_checks.MATRICES["007"],
            tools={key + ".py": digest(TOOLS / (key + ".py")) for key in names},
        )
        if integrity:
            header.update(skippedFixture=batch_integrity.FIXTURE)
        records = source.pop("groups")
        same(source, header)
        same(sorted(records), list("ABCD"))
        for g, group in records.items():
            body = group.copy()
            require(re.fullmatch("[0-9a-f]{64}", body.pop("log")), "Unexpected group log")
            if integrity:
                steps = body.pop("cases")
                same(body, dict(programs[g], exit=0, checkedBackup=True, matchesExpectedReads=True))
                for case, row in zip(batch_integrity.CASES, steps, strict=True):
                    item = row.copy()
                    require(
                        item.pop("matchesExpectedRead") is True and batch_integrity.validate(g, case, item),
                        "Review changed H054 result",
                    )
                result[g]["h054"] = {s["case"]: s["h054"] for s in steps}
            else:
                steps = body.pop("steps")
                same(body, dict(programs[g], exit=0, passed=True))
                for stage, row in zip(preference_retention.STAGES, steps, strict=True):
                    item = row.copy()
                    require(
                        item.pop("matches") is True and preference_retention.check(g, stage, item),
                        "Incomplete fresh preference state",
                    )
                result[g]["settingsRevisions"] = [s["revisions"][0] for s in steps]
    return result


SERVICE_CASES = (
    "installed",
    "online_backup",
    "backup_keys",
    "stage_restore",
    "restore_cleanup",
    "python_import",
    "restore_reconciliation",
    "restore_race",
    "reconciliation",
    "legacy_auth",
    "transfer",
    "prepare_upgrade",
    "upgrade_cli",
    "upgrade_rehearsal",
    "restore_triggers",
)
SERVICE_DRIVERS = "2ba4d9f24e3eae3ab724a7731b75921c33ca978bba2552ac364b792e66f96a29"
IMPORT_HTTP = (
    (15, 200),
    (20, 200),
    (27, 200),
    (45, 200),
    (45, 401),
    (68, 200),
    (68, 403),
    (79, 200),
    (79, 404),
)
TRIGGER_HTTP = (
    (9, 201),
    (20, 200),
    (22, 200),
    (27, 200),
    (27, 401),
    (30, 201),
    (45, 200),
    (56, 200),
    (57, 201),
    (79, 200),
    (111, 200),
)


def service_drivers(pins):
    from batch import git

    names = [
        "rust_matrix",
        "rust_regression",
        "rust_upgrade_rehearsal",
        *("test_rust_" + k for k in SERVICE_CASES),
    ]
    scripts = {k: sha256(git(ROOT, "show", f"{pins[BE]}:scripts/{k}.py")).hexdigest() for k in names}
    same(sha256(encoded(scripts)).hexdigest(), SERVICE_DRIVERS)
    return scripts


def sample_rows(suite):
    if suite == "python_import":
        pairs, sides = IMPORT_HTTP, ("mixed",)
    elif suite == "restore_triggers":
        pairs, sides = TRIGGER_HTTP, ("python", "rust")
    else:
        return []
    return sorted(
        (f"H{op:03d}", side, "checked" if code < 400 else "rejected", code)
        for op, code in pairs
        for side in sides
    )


def service_report(matrix, pins, group, report, channels, sha):
    """Rebuild each successful capture from the public reverse HTTP index, including empty captures."""
    from batch import INT

    build = matrix["groups"][group]
    ref = {"C": "A", "D": "B"}[group]
    source = dict(group=group, run=build["run"], batch=matrix["batch"])
    link = dict(
        **source,
        binary=build["binarySha256"],
        python=pins["main"],
        rust=pins[BE],
        web=build["frontendSha256"],
        controller=matrix["branches"][INT],
        service=sha,
        reference=ref,
        referenceWeb=matrix["groups"][ref]["run"],
    )
    same({k: channels.get(k) for k in link}, link)
    header = dict(**source, binarySha256=build["binarySha256"], inventory=pins["main"], excluded=["soak"])
    same({k: report.get(k) for k in header}, header)
    selected = set(SERVICE_CASES)
    require(
        not selected.intersection(
            report["initialFailures"] + report["remainingFailures"] + report["adaptedPasses"]
        ),
        "Mixed service attempts",
    )
    same(
        sorted(selected.intersection(report["noHttpSamples"])),
        sorted(k for k in selected if not sample_rows(k)),
    )
    observed = {k: [] for k in SERVICE_CASES}
    for op, sides in report["http"].items():
        for side, kinds in sides.items():
            for kind, codes in kinds.items():
                for status, scripts in codes.items():
                    for name in scripts:
                        if name in selected:
                            observed[name].append((op, side, kind, int(status)))
    samples = {}
    for name in SERVICE_CASES:
        entries = report["attempts"].get(name, [])
        require(len(entries) == 1, "Expected a single original service attempt")
        row = entries[0]
        require(
            set(row) == {"mode", "log", "exit", "seconds", "capture", "samples"}, "Unexpected service entry"
        )
        require(re.fullmatch("[0-9a-f]{64}", row["log"]), "Missing service log")
        observations = sorted(observed[name])
        same(observations, sample_rows(name))
        raw = dict(
            format="rust-contract-v1",
            script=f"test_rust_{name}.py",
            inventory=pins["main"],
            binarySha256=build["binarySha256"],
            observations=observations,
        )
        same(
            (row["mode"], row["exit"], row["samples"], row["capture"]),
            ("initial", 0, len(observations), sha256(encoded(raw, 2)).hexdigest()),
        )
        samples[name] = len(observations)
    return dict(initialPassed=len(samples), reconstructedCaptures=len(samples), samples=samples)


def summary():
    pins, matrix = offline_checks.reviewed("007")
    rollback_lab.review(FOLDER, pins)
    extra.drivers(TOOLS)
    names = {n: FOLDER / (n + ".json") for n in INPUTS}
    reports = {n: checked(p) for n, p in names.items()}
    base = dict(batch=matrix["batch"], source=pins["main"], rust=pins[BE])
    primary, repeats = first_attempts(matrix, "AC", reports["recovery-AC"])
    other, _ = first_attempts(matrix, "BD", reports["recovery-BD"])
    primary.update(other)
    return dict(
        stage="09",
        batch=matrix["batch"],
        pins=pins,
        programs=proof(matrix, "ABCD", web=True),
        evidence={n: digest(p) for n, p in names.items()},
        matrix=offline_checks.MATRICES["007"],
        pythonReference=reference_units(matrix, pins),
        serviceDrivers=service_drivers(pins),
        services={
            g: service_report(
                matrix,
                pins,
                g,
                reports["service-" + g],
                reports["channels-" + g],
                digest(names["service-" + g]),
            )
            for g in "CD"
        },
        independent=independent_states(matrix, pins, reports),
        first=primary,
        firstPassed=sum(r["passed"] for r in primary.values()),
        firstCount=sum(r["cases"] for r in primary.values()),
        boundaryRepeatsPassed=repeats,
        triggers=restoration(matrix, pins, reports["restore-triggers"]),
        inheritance=inheritance(matrix, reports["inheritance/report"]),
        authority=authority(matrix, base, reports["reconcile-state"]),
        personal=personal(matrix, base, reports["personal"]),
        offline=versions(
            offline(matrix, base, reports["migration-offline"], supplement=False)
            + offline(matrix, base, reports["migration/extra"], supplement=True)
        ),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--print", action="store_true", dest="write_stdout", help="emit a new summary on stdout"
    )
    args = parser.parse_args()
    result = summary()
    if args.write_stdout:
        print(encoded(result, indent=2).decode(), end="")
    else:
        same(result, checked(FOLDER / "migration/summary.json"))
        print(
            "007 migration evidence matches. First browser attempts:",
            result["firstPassed"],
            "/",
            result["firstCount"],
        )
