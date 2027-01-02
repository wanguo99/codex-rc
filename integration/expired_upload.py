"""Review the W16-214 archives and separately verify 010 page-only mock controls."""

import argparse
from collections import defaultdict
import csv
from hashlib import sha256
from itertools import product
import json
from pathlib import Path

from baseline_profiles import ENGINES
from batch import FE, ROOT, git, require
from candidate_methods import BATCH, BOOK, MATRIX, PINS
from d_only_review import checked, signature
import expired_upload_probe as probe
from scripts.build.common import digest, read
from upload_callers import ASSETS
from verify_matrix import expect

SOURCE = "39be40f24202725beea8f0ef4f7da905496c63fd"
FIRST = "c060cb0f93837bbc5f7abaa92d15e5862e7734ca7a8465c0ad925864968ceef9"
REPORT = BOOK / "expired-upload.json"
REVIEWED = "7eb174dc67e8fb38a9238d30eb5d326cf9e67977829ba95768b3138e711c0d7c"
PAIR = "upload_receipt_pair-case-"
CASES = ("button", "enter", "expired", "limits", "malformed")
VIEWS = ("desktop", "touch")
ORDER = tuple(product(VIEWS, ("H086", "H101")))


def fixed(path, commit=SOURCE):
    return git(ROOT, "show", f"{commit}:{path}")


def definitions():
    def row(path, index, ref):
        return json.loads(fixed("docs/" + path + ".jsonl", ref).splitlines()[index - 1])

    key = "W16-214"
    mapping = row("product-inventory/mappings/interaction-feature", 3038, PINS["main"])
    expect(mapping, id=key, features=["F11-026"])
    item = row("product-inventory/interactions/W16", 214, PINS["main"])
    expect(item, id=key, transport=["H101", "H027"], requires=["H027", "H045", "H086"])
    expect(
        row("progress/frontend-fe13-features", 4482, PINS[FE]),
        id=key,
        features=mapping["features"],
        transport=item["transport"],
        requires=item["requires"],
    )
    expect(row("progress/frontend-fe11-results", 3043, PINS[FE]), id=key, status="部分验证", service={})
    for n, extra in ((1468, "-narrow"), (1470, "")):
        sample = row("progress/frontend-fe10-2", n, PINS[FE])
        expect(sample, id=PAIR + "expired" + extra + "-rust", backend="rust")
        require(
            len(sample["variants"]) == 1 and set(sample["variants"][0]["engines"]) == ENGINES.keys(),
            "Unexpected sample coverage",
        )
        expect(
            sample["variants"][0]["reports"][0]["checks"][0],
            id=key,
            check="scripts/frontend_acceptance/upload_receipt_pair.mjs:198",
        )


def raw_runs(base, summary, selected):
    """Read only the matched stream and the selected task receipts. Do not import application code."""
    prefix = base / ".local" / f"integration-{summary['group']}-{BATCH}" / ".local"
    require(not base.is_relative_to(ROOT) and prefix.resolve() == prefix, "Wrong archive root")
    for run in summary["runs"]:
        serial = run["run"]
        if serial not in selected:
            continue
        paths = [
            p
            for p in prefix.glob(f"rust-replay-{summary['group']}-*")
            if digest(p / "results.jsonl") == run["resultsSha256"]
        ]
        require(len(paths) == 1, "Expected one original stream")
        folder = paths[0]
        snap = read(folder / "snapshot.json")
        lines = checked(folder / "results.jsonl", run["resultsSha256"]).splitlines()
        require(signature(snap) == run["snapshotSha256"] and len(lines) == run["received"], "Wrong snapshot")
        expect(snap["config"], binary=summary["binary"])
        for entry, case in selected[serial]:
            worker = json.loads(lines[entry["line"] - 1])
            job = entry["job"]
            expect(worker, name=job, **{k: entry[k] for k in ("logSha256", "rawSha256", "status")})
            checked(folder / (job + ".log"), entry["logSha256"])
            raw = json.loads(checked(folder / (job + ".jsonl"), entry["rawSha256"]))
            expect(
                raw, engine=entry["engine"], browserVersion=entry["version"], backend="rust", **snap["assets"]
            )
            if entry["status"] == "failed":
                expect(raw, failed=entry["stage"], line=entry["sourceLine"], kind="assertion", checks=[])
            else:
                ids = ["W16-214"] if case == "expired" else ["W15-013", "W16-001"]
                require([r["id"] for r in raw["checks"]] == ids + ["FE3.account.scope"], "Different checks")


def history(base=None):
    definitions()
    report = {}
    triage = fixed("docs/comparison/010/triage/rust/failures.tsv").decode().splitlines()
    rows = {r["输入"]: r for r in csv.DictReader(triage, delimiter="\t") if r["组"] == "D"}
    for number, group in product(("001", "007", "010"), "CD"):
        folder = f"docs/acceptance/{number}"
        matrix = json.loads(fixed(folder + "/matrix.json"))
        root = f"{folder}/archive-{group}/"
        source = json.loads(fixed(root + "summary.json"))
        jobs = fixed(root + "jobs.jsonl")
        run = matrix["groups"][group]
        expect(
            source,
            group=group,
            run=run["run"],
            batch=matrix["batch"],
            binary=run["binarySha256"],
            sha256=run["frontendSha256"],
            jobsSha256=sha256(jobs).hexdigest(),
        )
        for filename in ("upload_receipt_pair.mjs", "upload_receipt_pair.py", "registry_fixture.mjs"):
            key = "scripts/frontend_acceptance/" + filename
            require(fixed(key, source["commit"]) == fixed(key, PINS[FE]), "New expiry fixture")
        if number == "010":
            expect(source, commit=PINS[FE], batch=BATCH)
        entries = defaultdict(list)
        for n, line in enumerate(jobs.splitlines(), 1):
            row = json.loads(line)
            if row["job"].startswith(PAIR):
                entries[row["job"]].append((n, row))
        require(len(entries) == 30, "Incomplete upload task set")
        by_job = {}
        selected = defaultdict(list)
        for case, view, engine in product(CASES, VIEWS, ENGINES):
            name = PAIR + case + ("-narrow" if view == "touch" else "") + "-rust-" + engine
            attempts = entries[name]
            require(
                len(attempts) == (1 if attempts[0][1]["status"] == "observed" else 2),
                "Unexpected attempt count",
            )
            if case != "expired" and number != "010":
                continue
            if number == "010" and group == "D" and case == "expired":
                record = expect(
                    rows[name],
                    历史关联W="W16-214",
                    历史位置="frontend-fe10-2.jsonl:" + ("1468" if view == "touch" else "1470"),
                )
                require(
                    [int(v.split("/")[0]) for v in record["本组记录"].split("|")] == [n for n, _ in attempts],
                    "Wrong triage lines",
                )
            result = []
            for n, r in attempts:
                if number == "010":
                    passed = case == "limits" or (case == "expired" and group == "C")
                    expect(r, engine=engine, status="observed" if passed else "failed")
                    selected[r["run"]].append((r, case))
                if r["status"] == "failed":
                    stage, line_no = {
                        "expired": ("W16-214", 35),
                        "malformed": ("FE6.Rust.upload.blocked", 35),
                    }.get(case, ("login", 152))
                    expect(r, failure="assertion", stage=stage, sourceLine=line_no)
                else:
                    require(r["status"] == "observed", "Unknown historical status")
                result.append([n, r["run"], r["line"], r["status"], r.get("stage"), r.get("sourceLine")])
            by_job[name] = result
        if base and number == "010":
            raw_runs(base, source, selected)
        report[number + group] = dict(jobsSha256=source["jobsSha256"], cases=by_job)
    return report


def check_row(row, engine, view, deny, more):
    sent = deny == "H101"
    replies = ([["H086", 200], ["H101", 401]] if sent else [["H086", 401]]) + [["H027", 200]]
    # Initial Chromium can only see synchronous frames. A missing site stays a failed observation.
    sites = ([[33856]] if more else [[]]) if engine == "chromium" else []
    reference = dict(
        engine=engine,
        view=view,
        deny=deny,
        phase="complete",
        version=ENGINES[engine],
        requests=[op for op, _ in replies],
        replies=replies,
        files=["first"] if sent else [],
        writes=[0, 0, 0],
        other401=0,
        anonymous=True,
        events=1,
        workspaces=0,
        login=True,
        readSites=sites,
        matched=sites != [[]],
    )
    require(signature(row) == signature(reference), "Different mock outcome or extra unreviewed fields")


def mock(more, folder=None, public=None):
    source = read(folder / "source.json") if folder else public["source"]
    web = json.loads(checked(BOOK / "matrix.json", MATRIX))["groups"]["D"]
    expected = {"chromium": 0} if more else {"chromium": 1, "firefox": 0, "webkit": 0}
    job = sha256(probe.script(ASSETS["010"][0], more, PINS[FE])).hexdigest()
    expect(
        source,
        batch=BATCH,
        group="D",
        pins=PINS,
        run=web["run"],
        web=web["frontendSha256"],
        job=job,
        exit=expected,
    )
    require(
        source["probe"]
        in ([digest(Path(probe.__file__))] if more else [FIRST, digest(Path(probe.__file__))]),
        "Wrong driver",
    )
    require(
        set(source) == set("batch group pins run web job exit logs probe".split())
        and source["logs"].keys() == expected.keys(),
        "Unexpected fields",
    )
    result = {}
    for engine in expected:
        if folder:
            raw = checked(folder / (engine + ".log"), source["logs"][engine])
            rows = [
                json.loads(line.removeprefix(b"EXPIRED "))
                for line in raw.splitlines()
                if line.startswith(b"EXPIRED ")
            ]
        else:
            rows = public["observations"][engine]
        for row, (view, deny) in zip(rows, ORDER, strict=True):
            check_row(row, engine, view, deny, more)
        result[engine] = rows
    return dict(source=source, observations=result)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--first", type=Path)
    parser.add_argument("--async-callers", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    require(
        len({bool(k) for k in vars(args).values()}) == 1,
        "Select all new sources or verify the published report",
    )
    base = args.archive.resolve(strict=True) if args.archive else None
    known = json.loads(checked(REPORT, REVIEWED)) if not base else {}
    data = dict(
        scope="010 D Web mock only",
        source=SOURCE,
        archives=history(base),
        nativeCounts=None,
        first=mock(False, args.first, known.get("first")),
        asyncCallers=mock(True, args.async_callers, known.get("asyncCallers")),
    )
    if args.out:
        with args.out.open("x") as out:
            print(json.dumps(data, sort_keys=True, ensure_ascii=False, indent=2), file=out)
    else:
        require(signature(known) == signature(data), "Report mismatch")
    print("W16-214 archives 001/007/010 C,D. 12 page-only cases, 4 additional Chromium traces.")


if __name__ == "__main__":
    main()
