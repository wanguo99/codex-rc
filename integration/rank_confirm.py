"""Reconcile the 010 B rank-confirm first failure, repeat and separate synthetic observations."""

import argparse
from functools import cache
from hashlib import sha256
import json
from pathlib import Path
import re

from batch import FE, ROOT, git, require
from candidate_controls import sources
from rank_confirm_probe import CASE, PINS, PREFIX, PROJECTED, SNAPSHOT, SOURCES, projected, traced
from rank_confirm_run import DRIVERS, verify_drivers
from rollup import identity, tls_files, verify
from scripts.build.common import digest

PAGES = ("001", "007", "010")
ARCHIVE = "6c2bde0315f1f470be146986c7d1c9eff431d9f2"
SCREEN = ("chromium", "touch")
BROWSER = "158.0.8127.18"
SOURCE_FILES = (
    *(str(PREFIX / name) for name in SOURCES),
    "scripts/rust_fixture.py",
    "rust-frontend/tests/session-filter.mjs",
    "rust-frontend/tests/fixture-browser.mjs",
)
SORT_FILES = (
    "features/catalog/sessionReorderStore.ts",
    "features/catalog/preferencesStore.ts",
    "shared/browser/rowDrag.ts",
    "domain/sessionOrder.ts",
    "SessionRow.vue",
)
FINAL = "INT.ranks.revision.1-1.1-1.3-2.3-2.1"
ORDER = "INT.ranks.last.200.0213.0213.0213"
GEOMETRY = "INT.ranks.box.2.2.2.0"
TAGS = ("ranks-gesture", "ranks-point", "ranks-live", "ranks-sync", CASE)
FOLDERS = ("first", "repeat", "isolated1", "isolated2", "setup", "observed")


def fingerprint(data):
    return sha256(data).hexdigest()


def snapshot(path):
    return git(ROOT, "show", ARCHIVE + ":" + str(path))


def row_is(row, case, ok, batch, proof):
    require(
        row["group"] == "B"
        and row["case"] == case
        and row["batch"] == batch
        and row["run"] == proof["run"]
        and row["passed"] is ok
        and type(row["exit"]) is int
        and row["exit"] == int(not ok),
        "Wrong candidate, case or verdict",
    )


def historical(number):
    """Use the per-run identifiers and inputs, never carry forward an earlier verdict."""
    require(number in PAGES, "Unsupported cohort")
    book = Path("docs/acceptance") / number
    pins = json.loads(snapshot(f"integration/batches/{number}.json"))
    web = pins[FE]
    matrix = json.loads(snapshot(book / "matrix.json"))
    require({k: v["commit"] for k, v in matrix["branches"].items()} == pins, "Wrong freeze")
    proof, batch = matrix["groups"]["B"], matrix["batch"]
    files = {}

    def lines(name):
        raw = snapshot(book / (name + ".jsonl"))
        files[name] = fingerprint(raw)
        return [json.loads(s) for s in raw.splitlines()]

    base = lines("ranks")
    for case, index in (("ranks-session", 55), ("ranks-receipt", 43)):
        for k in range(index, index + 6):
            row = base[k - 1]
            row_is(row, case, True, batch, proof)
            require(
                row["assets"] is True and (case != "ranks-session" or "W09-241" in row["checks"]),
                "Missing base receipt",
            )
        require(
            {identity(r)[2:] for r in base[index - 1 : index + 5]}
            == {(e, v) for e in ("chromium", "firefox", "webkit") for v in ("desktop", "touch")},
            "Different engine set",
        )
    malformed = lines("ranks-reads")[6:8]
    for engine, row in zip(("chromium", "firefox"), malformed, strict=True):
        row_is(row, "ranks-reads", True, batch, proof)
        require(
            identity(row)[2:] == (engine, "desktop")
            and [v for v in row["checks"] if v.startswith("INT.ranks.reads.")]
            == [f"INT.ranks.reads.W09-{i}.1.1.1.1.1" for i in range(226, 239)],
            "Different malformed receipt behavior",
        )
    table = {}
    for tag in TAGS:
        pair = lines(tag)[2:4]
        for case, row in zip(("clients", tag), pair, strict=True):
            ok = not (case == CASE and number == "010")
            row_is(row, case, ok, batch, proof)
            require(
                identity(row)[2:] == SCREEN and row["browser"] == BROWSER and row["assets"] is True,
                "Different geometry environment",
            )
        steps = pair[1]["checks"]
        require("W09-239" in steps and "W09-127" in steps, "Missing conflict handling")
        if tag != "ranks-gesture":
            require(GEOMETRY in steps, "Unexpected B movement")
        if ok:
            require(
                ORDER in steps
                and ("INT.ranks.confirmed" if tag == CASE else "W09-241") in steps
                and (tag not in ("ranks-sync", CASE) or FINAL in steps),
                "Different final order",
            )
        else:
            require(
                pair[1].get("line") == 149
                and pair[1].get("reason") == "fixture-or-report"
                and steps[-1] == pair[1].get("failure") == GEOMETRY
                and FINAL not in steps,
                "Different initial interruption",
            )
        table[tag] = dict(passed=ok, checks=[v for v in steps if v.startswith("INT.ranks.")])
    return dict(
        pins=pins,
        batch=batch,
        run=proof["run"],
        web=proof["frontendSha256"],
        files=files,
        geometry=table,
        fixtures={f: fingerprint(git(ROOT, "show", web + ":" + f)) for f in SOURCE_FILES},
        ordering={f: fingerprint(git(ROOT, "show", web + ":rust-frontend/src/" + f)) for f in SORT_FILES},
    )


@cache
def reference():
    data = {n: historical(n) for n in PAGES}
    require(
        data["010"]["pins"][FE] == PINS and len({d["pins"]["main"] for d in data.values()}) == 1,
        "Different baseline",
    )
    require(all(d["fixtures"] == data["010"]["fixtures"] for d in data.values()), "Different drivers")
    require(all(d["ordering"] == data["010"]["ordering"] for d in data.values()), "Changed order files")
    for tag in ("ranks", "ranks-reads", *TAGS):
        review = json.loads(snapshot("docs/acceptance/010/retests/" + tag + ".json"))
        require(
            review["batch"] == data["010"]["batch"]
            and review["sources"] == {tag + ".jsonl": data["010"]["files"][tag]}
            and [r["key"][1] for r in review["compared"] if r["key"][0] == "B"]
            == ([CASE] if tag == CASE else []),
            "Unexpected B retest",
        )
    return data


def equal(actual, wanted):
    require(
        json.dumps(actual, sort_keys=True) == json.dumps(wanted, sort_keys=True),
        "Different rank evidence or unexpected fields",
    )


def pointer_trace(trace):
    require(set(trace) == {"control", "child", "native"}, "Missing telemetry")
    equal(trace["child"], dict(exit=0, empty=False, hasStderr=False))
    equal(trace["native"], [dict(scopedLists=3, writes=0), dict(scopedLists=2, writes=0)])
    expected = dict(
        routed=True,
        allowed=True,
        fetchedStatus=200,
        released=True,
        aborted=True,
        requests=1,
        requestFailed=1,
        pointers=dict(pointerdown=1, pointermove=1, pointerup=1, pointercancel=0, lostpointercapture=1),
    )
    equal(trace["control"], expected)


def fixed_steps():
    pair = [json.loads(row) for row in snapshot("docs/acceptance/010/ranks-confirm.jsonl").splitlines()][2:4]
    repeat = json.loads(snapshot("docs/acceptance/010/retests/ranks-confirm.json"))
    require(
        repeat["sources"] == {"ranks-confirm.jsonl": reference()["010"]["files"][CASE]}
        and repeat["batch"] == pair[0]["batch"],
        "Wrong repeat reference",
    )
    equal(
        repeat["compared"], [dict(first=4, key=["B", CASE, *SCREEN], line=2, passed=False, source="repeat")]
    )
    cp = repeat["repeat"]
    equal(cp[0], pair[0])
    require(
        not cp[1]["assets"]
        and cp[1]["checks"] == []
        and cp[1]["failure"] == "unverified"
        and cp[1]["reason"] == "fixture-or-report"
        and "line" not in cp[1],
        "Wrong empty report",
    )
    row_is(cp[1], CASE, False, pair[0]["batch"], {"run": pair[0]["run"]})
    return pair, cp


def diagnostic(errors, data):
    def mark(name):
        found = re.findall(r"^INT\.rank\." + name + r" (.+)$", errors.decode(), re.M)
        require(len(found) == 1, "Unexpected count of diagnostic records")
        return json.loads(found[0])

    trace = dict(control=data["rankTrace"], child=mark("child"), native=mark("native"))
    pointer_trace(trace)
    return trace


def reason(name, case, raw, errors):
    if name == "setup":
        require(
            not raw
            and errors.endswith(b"OSError: AF_UNIX path too long\n")
            and b"sock.bind(path)" in errors
            and b"INT.rank" not in errors,
            "Different fixture startup failure",
        )
        return "socket-path"
    if name == "first" and case == CASE:
        require(
            raw
            and b'/runtime_pair.py", line 106, in probe' in errors
            and errors.endswith(b"AssertionError: python runtime pair failed\n"),
            "Different first report",
        )
        return "held-timeout"
    if name == "repeat" and case == CASE:
        require(
            not raw
            and b'/runtime_pair.py", line 102, in probe' in errors
            and errors.endswith(b"AssertionError: python browser produced no runtime report\n"),
            "Different repeat",
        )
        return "no-report"
    require(not errors or (case == CASE and name == "observed"), "Unexpected warning")
    return "complete"


def examine(folder, name, expected, pub):
    folder = folder.resolve(strict=True)
    proof = pub["groups"]["B"]
    source = (folder / "results.jsonl").read_bytes()
    rows = [json.loads(line) for line in source.splitlines()]
    public_first, public_repeat = fixed_steps()
    result = dict(ledger=fingerprint(source))
    for i, (case, row) in enumerate(zip(("clients", CASE), rows, strict=True)):
        require(identity(row) == ("B", case, *SCREEN), "Different pair")
        path = folder / "private" / f"B-{case}-chromium-touch"
        raw = path.with_suffix(".out").read_bytes()
        errors = path.with_suffix(".err").read_bytes()
        clean = verify(row, raw, expected, pub["batch"], proof)
        kind = reason(name, case, raw, errors)
        if name in ("first", "repeat"):
            equal(clean, (public_first if name == "first" else public_repeat)[i])
        if kind == "complete":
            if case == "clients":
                equal(clean, public_first[0])
            else:
                require(
                    clean["passed"] and clean["assets"] and clean["browser"] == BROWSER,
                    "An independent attempt failed; retain it for review",
                )
                checks = public_first[1]["checks"] + [
                    FINAL,
                    ORDER,
                    "INT.ranks.confirmed",
                    "FE3.account.scope",
                    "FE3.account.scope",
                ]
                equal(clean["checks"], checks)
        data = json.loads(raw) if raw else {}
        if case == CASE and raw:
            require(
                all(
                    q["viewport"] == dict(width=390, height=844) and q["input"] == "touch"
                    for q in data["checks"]
                ),
                "Wrong viewport",
            )
        trace = None
        if name == "observed" and case == CASE:
            trace = diagnostic(errors, data)
        if kind == "held-timeout":
            require(data["line"] == 149 and data["kind"] == "exception", "Not the observed timer")
        result[case] = dict(
            stdout=fingerprint(raw),
            bytes=len(raw),
            stderr=fingerprint(errors),
            phase=kind,
            row=clean,
            trace=trace,
        )
    return result


def generate(args):
    verify_drivers()
    pins, pub, _ = sources("010", args.matrix.resolve(strict=True))
    require(pins == reference()["010"]["pins"], "Different 010 source")
    proof = pub["groups"]["B"]
    expected = tls_files(args.matrix / "output" / proof["profile"] / "target/frontend/dist")
    original = projected()
    scripts = traced(original)
    result = dict(
        snapshot=ARCHIVE,
        tools=SNAPSHOT,
        driverSha256={name: digest(ROOT / "integration" / name) for name in DRIVERS},
        projected=PROJECTED,
        controls={k: fingerprint(v) for k, v in scripts.items()},
        reference=reference(),
        tls=expected,
        attempts={},
    )
    unique = set()
    for name in FOLDERS:
        path = getattr(args, name)
        if path is not None:
            stat = (path / "results.jsonl").stat()
            key = (stat.st_dev, stat.st_ino)
            require(key not in unique, "Same attempt supplied twice")
            unique.add(key)
            result["attempts"][name] = examine(path, name, expected, pub)
    check(result)
    return result


def check(report):
    """Recompute inputs and verify the public counters without using any private files."""
    require(
        report["snapshot"] == ARCHIVE and report["tools"] == SNAPSHOT and report["projected"] == PROJECTED,
        "Wrong frozen sources",
    )
    equal(report["reference"], reference())
    equal(
        report["driverSha256"],
        {name: fingerprint(git(ROOT, "show", SNAPSHOT + ":integration/" + name)) for name in DRIVERS},
    )
    equal(report["controls"], {k: fingerprint(v) for k, v in traced(projected()).items()})
    first, repeat = fixed_steps()
    trials = report["attempts"]
    require(
        set(trials) == set(FOLDERS) or set(trials) == set(FOLDERS) - {"setup"},
        "Missing or extra rank attempt",
    )
    for name, run in trials.items():
        require(re.fullmatch("[a-f0-9]{64}", run["ledger"]), "Missing ledger digest")
        for i, case in enumerate(("clients", CASE)):
            item = run[case]
            row = item["row"]
            require(identity(row) == ("B", case, *SCREEN), "Wrong group")
            active = name != "setup"
            ok = active and (name not in ("first", "repeat") or not i)
            row_is(row, case, ok, first[0]["batch"], {"run": first[0]["run"]})
            if name in ("first", "repeat"):
                equal(row, (first if name == "first" else repeat)[i])
            if ok:
                target = (
                    first[0]["checks"]
                    if not i
                    else first[1]["checks"]
                    + [FINAL, ORDER, "INT.ranks.confirmed", "FE3.account.scope", "FE3.account.scope"]
                )
                require(row["assets"] is True and row["browser"] == BROWSER, "Evidence missing")
                equal(row["checks"], target)
            phase = (
                "complete"
                if ok
                else "socket-path"
                if not active
                else "held-timeout"
                if name == "first"
                else "no-report"
            )
            empty = phase in ("socket-path", "no-report")
            require(
                item["phase"] == phase
                and (item["bytes"] == 0) == empty
                and (item["stdout"] == fingerprint(b"")) == empty
                and row["assets"] is not empty,
                "Wrong execution boundary",
            )
            if name == "observed" and i:
                pointer_trace(item["trace"])
            else:
                require(item["trace"] is None, "Diagnostics attributed to an unobserved run")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("matrix", "first", "repeat", "isolated1", "isolated2", "observed", "out"):
        p.add_argument(name, type=Path)
    p.add_argument("--setup", type=Path, help="Original supplemental startup failure, if present")
    args = p.parse_args()
    result = generate(args)
    with args.out.open("x", encoding="utf-8") as fp:
        json.dump(result, fp, ensure_ascii=False, sort_keys=True, indent=2)
        fp.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
