"""Recalculate fixed-load aggregates. Keep only typed counters and reviewed UI check names."""

import argparse
from hashlib import sha256
from itertools import product
import json
from math import ceil, isfinite
from pathlib import Path
import re

from batch import FE, ROOT, git, read_pins
from load_lab import JOBS
from paired import ENGINES
from scripts.build.common import digest, require
from verify_matrix import checked

UI = ("breakpoints", "landscape", "rail", "panel", "motion", "accessible")
NUMERIC = {
    "switching": "switches subscribed sockets growth reopened",
    "usage": "documents nodes jsEventListeners",
    "reading": "drift jumped followed ordered getCount beforeJump bytes cursor gaps duplicates",
    "delivery": "count writes pollsSuppressed paintP95 echoP95 bytes missing duplicates replaced blank unread longTasks frames",
    "gets": "transcript catalog control pending operations other",
}


def fields(row, names):
    result = {k: row[k] for k in names.split()}
    require(
        all(type(v) in (int, float, bool) and isfinite(v) or v is None for v in result.values()),
        "Invalid counter",
    )
    return result


def percentile(values, p):
    require(values and all(type(v) in (int, float) and isfinite(v) for v in values), "Not a sample")
    return sorted(values)[ceil(len(values) * p) - 1]


def catalog(rows, n):
    require(type(n) is int and 1 <= n <= 7 and len(rows) == 2 * n + 2, "Wrong sample count")
    series = [[], []]
    for i, r in enumerate(rows[:-2]):
        index = i % 2 ^ (i // 2 % 2)
        require(
            r["index"] == index
            and r["iteration"] == i // 2 + 1
            and r["collect"] is False
            and r["heapDelta"] == r["heap2"] - r["heap1"]
            and 0 < r["first"] <= r["full"]
            and r["reads"] > 0,
            "Invalid catalog sample",
        )
        series[index].append(r)
    results = {}
    for i, group in enumerate(series):

        def median(key, fn=lambda value: value, items=group):
            return percentile([fn(entry[key]) for entry in items], 0.5)

        computed = dict(
            index=i,
            samples=n,
            collect=False,
            engine="chromium",
            firstRows=median("firstRows"),
            firstFrameMs=median("first"),
            allRowsMs=median("full"),
            dom=median("dom"),
            loadLongTasks=median("loadLong", len),
            dragLongTasks=median("dragLong", len),
            dragFrameP95=percentile([gap for r in group for gap in r["gaps"]], 0.95),
            rectReads=median("reads"),
            heapBytes=median("heap1"),
            heapDelta=median("heapDelta"),
        )
        require(rows[-2 + i] == computed, "Changed catalog summary")
        results["AB"[i]] = computed
    return results


def timeline(rows, engine, *, missed_desktop=False):
    require(len(rows) == 6, "Incomplete timeline")
    require(not missed_desktop or engine == "webkit", "Unexpected reading follow-up")
    results = {}
    for i, name in enumerate(("desktop", "mobile")):
        a, b, c = rows[3 * i : 3 * i + 3]
        require(all(r["engine"] == engine and r["device"] == name for r in (a, b, c)), "Wrong viewport")
        sw = fields(a["switching"], NUMERIC["switching"])
        read = fields(b["reading"], NUMERIC["reading"])
        sent = fields(c, NUMERIC["delivery"])
        gets = fields(c["gets"], NUMERIC["gets"])
        switches = 60 if engine == "chromium" else 20
        require(
            sw["switches"] == sw["subscribed"] == switches
            and sw["sockets"] == 1
            and sw["growth"] == 0
            and sw["reopened"] in (None, False),
            "Switching budget",
        )
        if engine == "chromium":
            raw = a["switching"]
            heap = raw["heap"]
            dom = [fields(item, NUMERIC["usage"]) for item in raw["dom"]]
            require(
                len(heap) == len(dom) == 3
                and all(type(x) is int and x >= 0 for x in heap + [d["jsEventListeners"] for d in dom])
                and heap[-1] - heap[0] <= 1024 * 1024
                and dom[-1]["jsEventListeners"] - dom[0]["jsEventListeners"] <= 5,
                "Resource budget",
            )
            sw.update(heap=heap, dom=dom)
        require(
            read["drift"] <= 3
            and read["jumped"] is False
            and read["followed"] is (not (missed_desktop and name == "desktop"))
            and read["ordered"] is read["cursor"] is True
            and read["getCount"] <= 3
            and read["beforeJump"] == 2
            and read["gaps"] == read["duplicates"] == 0,
            "Reading budget",
        )
        require(
            sent["count"] == 100
            and sent["writes"] == 101
            and 0 <= sent["paintP95"] <= 100
            and all(sent[k] == 0 for k in ("missing", "blank", "unread", "replaced", "duplicates"))
            and gets["transcript"] == gets["catalog"] == 0,
            "Send budget",
        )
        results[name] = dict(switching=sw, reading=read, delivery=sent | dict(gets=gets))
    return results


def check_id(value):
    require(re.fullmatch(r"W\d{2}-\d{3}(?:\.[a-zA-Z0-9-]+)?", value), "Unexpected UI check")
    return value


def viewport(job, engine, rows, log, code):
    require(all(r.get("engine", engine) == engine for r in rows), "Unexpected browser")
    if job == "rail":
        ids = [check_id(r["id"]) for r in rows]
        require(
            len(ids) == len(set(ids)) == 25 and all(type(r["focused"]) is bool for r in rows), "Rail coverage"
        )
        lost = [r["id"] for r in rows if not r["focused"]]
        require(
            (code == 0 and not lost)
            or (code == 1 and lost and "workspace-rail-return.mjs:168:" in log and "ERR_ASSERTION" in log),
            "Unexpected focus failure",
        )
        return dict(ids=ids, lost=lost)
    if job == "accessible" and code == 1:
        require(
            engine == "chromium"
            and "workspace-accessibility.mjs:103:" in log
            and "page.waitForFunction: Timeout 30000ms exceeded" in log,
            "Unexpected zoom timeout",
        )
    else:
        require(code == 0, "Review new UI failure")
    if job == "landscape":
        require(
            len(log.splitlines()) == 3
            and all(l.startswith("PASS ") and l.endswith(engine) for l in log.splitlines()),
            "Missing landscape outcome",
        )
        return dict(passed=3)
    if job == "breakpoints":
        require(
            [r["touch"] for r in rows] == [False, True]
            and [r["checked"] for r in rows] == [15, 29]
            and all(type(r["reads"]) is int and r["reads"] >= 0 and r["sockets"] == 1 for r in rows),
            "Breakpoint coverage",
        )
        return dict(samples=[fields(r, "touch checked reads sockets") for r in rows])
    result = {}
    if job in ("panel", "motion"):
        ids = [check_id(r["ok"]) for r in rows if "ok" in r]
        require(len(ids) == (22 if job == "panel" else 4), "Incomplete panel")
        result["ids"] = ids
        if job == "panel":
            (arrows,) = [fields(r, "arrows minContrast") for r in rows if "arrows" in r]
            result["arrows"] = arrows
    if job in ("panel", "accessible"):
        surveys = [r for r in rows if "incomplete" in r]
        require(len(surveys) == (3 if job == "panel" else 13 - code), "Incomplete survey")
        warnings = {}
        for item in surveys:
            require(item["violations"] == [], "Review accessibility violations")
            for warning in item["incomplete"]:
                key, n = warning if job == "panel" else (warning["id"], warning["nodes"])
                require(
                    key in ("bypass", "color-contrast", "label-content-name-mismatch")
                    and type(n) is int
                    and n >= 0,
                    "Review accessibility warning",
                )
                warnings[key] = warnings.get(key, 0) + n
        result.update(surveys=len(surveys), incompleteNodes=warnings, violations=0)
        if code:
            result["failure"] = "zoom-save-focus"
    return result


def startup(rows, log, engine):
    """Mirror the upstream request budgets and compare the independent summary."""
    require(
        len(rows) == 15 and log.endswith("PASS local request budgets (latency is observational)\n"),
        "Incomplete startup run",
    )
    limits = {"message": 10, "approvalOpen": 20, "approvalSubmit": 22, "ordinaryReads": 16}
    summaries, peaks = {}, {}
    for name in ("fast", "120ms", "150ms", "150ms-slow-peer", "active-first"):
        samples = [row for row in rows if row["scenario"] == name]
        require(sorted(row["sample"] for row in samples) == [1, 2, 3], "Missing request trial")
        times, counts = [], []
        for row in samples:
            require(row["engine"] == engine, "Unexpected engine")
            delay = row["marks"]["message"]
            require(type(delay) in (float, int) and isfinite(delay) and delay > 0, "Missing measurement")
            times.append(delay)
            start = row["startup"]
            total = start["startedTotal"]
            require(
                type(total) is int and 1 <= total <= 24 and start["startedIdentity"] == 1, "Startup budget"
            )
            counts.append(total)
            for phase, cap in limits.items():
                required = (
                    name == "fast" and row["sample"] == 1 if phase == "ordinaryReads" else name == "120ms"
                )
                if not required and phase not in row:
                    continue
                require(phase in row and row[phase]["startedIdentity"] == 0, "Missing phase or identity poll")
                requests = row[phase]["startedTotal"]
                require(type(requests) is int and int(required) <= requests <= cap, "Business request budget")
                peaks[phase] = max(peaks.get(phase, 0), requests)
        summaries[name] = dict(medianMs=sorted(times)[1], maxMs=max(times), maxRequests=max(counts))
    require(json.loads("\n".join(log.splitlines()[16:-1])) == summaries, "Inconsistent latency summary")
    return dict(samples=len(rows), scenarios=summaries, peakRequests=peaks)


def collect(dirs, matrix, jobs):
    expected = {g: matrix["groups"][g]["frontendSha256"] for g in "AB"}
    commit = matrix["branches"][FE]["commit"]
    fixtures = {
        job: sha256(git(ROOT, "show", f"{commit}:rust-frontend/tests/{JOBS[job]}.mjs")).hexdigest()
        for job in {key[1] for key in jobs}
    }
    items = {}
    for folder in dirs:
        for line in (folder / "results.jsonl").read_text().splitlines():
            row = json.loads(line)
            key = group, job, engine = (row["group"], row["job"], row["engine"])
            require(key in jobs, "Unexpected or repeated test")
            jobs.remove(key)
            label = "-".join(key)
            file = folder / (label + ".log")
            code = row["exit"]
            require(
                row["batch"] == matrix["batch"]
                and row["frontendSha256"] == expected
                and row["fixture"] == fixtures[job]
                and row["log"] == digest(file)
                and type(code) is int
                and code in (0, 1)
                and type(row["seconds"]) in (int, float)
                and 0 < row["seconds"] < 86400,
                "Test provenance",
            )
            log = file.read_text()
            rows = [json.loads(l) for l in log.splitlines() if l.startswith('{"')]
            if job in UI:
                result = viewport(job, engine, rows, log, code)
            elif job == "startup":
                require(code == 0, "Review failed startup job")
                result = startup(rows, log, engine)
            elif code and key == ("A", "timeline", "webkit"):
                from candidate_series import CANDIDATES

                require(
                    matrix["batch"] == CANDIDATES["010"][0] and len(rows) == len(log.splitlines()),
                    "Review new reading failure",
                )
                result = timeline(rows, engine, missed_desktop=True)
            else:
                require(code == 0 and len(rows) == len(log.splitlines()), "Unexpected load failure")
                result = catalog(rows, row["samples"]) if job == "catalog" else timeline(rows, engine)
            items[label] = dict(
                exit=code, seconds=row["seconds"], log=row["log"], fixture=row["fixture"], result=result
            )
    require(not jobs, "Missing load test")
    return items


def retry_jobs(batch, first):
    from candidate_series import CANDIDATES

    failed = {k for k, row in first.items() if row["exit"]}
    if batch == "82df2e9cf94b42e9a5402b0995879a91":
        # 001 repeated two Chromium cases only. Keep its original selection.
        jobs = set(product("A", ("rail", "accessible"), ("chromium",)))
    else:
        require(
            batch == "0758f07e88b04e8ab9c79280b0d73ac0" or batch in {item[0] for item in CANDIDATES.values()},
            "Review the new load matrix",
        )
        jobs = {k for k in product("AB", UI, ENGINES) if "-".join(k) in failed}
        if batch == CANDIDATES["010"][0] and "A-timeline-webkit" in failed:
            reading = first["A-timeline-webkit"]["result"]
            require(
                reading["desktop"]["reading"]["followed"] is False
                and reading["mobile"]["reading"]["followed"] is True,
                "Only repeat the reviewed WebKit reading failure",
            )
            jobs.add(("A", "timeline", "webkit"))
        require(len(jobs) == len(failed), "Review non-UI failure")
    require({"-".join(k) for k in jobs} <= failed, "Retest unrelated to first failure")
    return jobs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pins", type=Path)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--first", type=Path, required=True, nargs="+")
    parser.add_argument("--retest", type=Path, nargs="+", default=[])
    parser.add_argument("--startup", type=Path)
    a = parser.parse_args()
    data = checked(a.matrix.absolute())
    pins = read_pins(a.pins)
    require(pins == {k: r["commit"] for k, r in data["branches"].items()}, "Different version")
    if data["batch"] not in ("82df2e9cf94b42e9a5402b0995879a91", "0758f07e88b04e8ab9c79280b0d73ac0"):
        from candidate_series import candidate_number, ROOT
        from observations import inputs_for

        approved, _ = inputs_for(ROOT / "docs/acceptance" / candidate_number(pins), pins)
        require(approved == data, "Unreviewed load inputs")
    jobs = set(product("AB", (*UI, "timeline"), ENGINES)) | {("AB", "catalog", "chromium")}
    first = collect(a.first, data, jobs)
    dirs = [folder.resolve() for folder in (*a.first, *a.retest)]
    require(len(dirs) == len(set(dirs)), "Use separate result directories")
    selection = retry_jobs(data["batch"], first)
    require(bool(selection) == bool(a.retest), "Check retest selection")
    retry = collect(a.retest, data, selection)
    result = dict(
        batch=data["batch"],
        web={g: data["groups"][g]["frontendSha256"] for g in "AB"},
        harness=data["branches"][FE]["commit"],
        first=first,
        retest=retry,
    )
    if a.startup:
        result["startup"] = collect([a.startup], data, set(product("AB", ("startup",), ENGINES)))
    with a.output.open("x") as f:
        print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2), file=f)
    print(
        "Validated",
        len(first),
        "cases,",
        sum(bool(r["exit"]) for r in first.values()),
        "first failures,",
        len(retry),
        "rechecks",
    )


if __name__ == "__main__":
    main()
