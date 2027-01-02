"""Match complete C and D archive histories by immutable FE10 job and browser identity."""

import argparse
from collections import Counter
import csv
from dataclasses import replace
from pathlib import Path

import archive_triage as triage
from batch import BE, ROOT, read_pins, require
import candidate_rust_archive as archive

HEADER = "组 输入 内核 历史位置 007各次行 007各次结果 010各次行 010各次结果 末次变化 历史关联W".split()


def load(number, ids):
    pins = read_pins(ROOT / f"integration/batches/{number}.json")
    name, matrix = triage.reviewed(pins)
    require(
        name == number and all(pins[k] == archive.PINS[k] for k in ("main", BE)),
        "Changed main, backend or matrix",
    )
    jobs = triage.source(pins)
    groups = {
        g: archive.load_archive(ROOT / f"docs/acceptance/{number}/archive-{g}", g, matrix, pins, jobs, ids)
        for g in "CD"
    }
    return jobs, groups


def compare(group, before, after, jobs):
    require(group in ("C", "D"), "Only C and D")
    for history in (before, after):
        archive.complete(history, jobs.keys())
    rows = []
    counts = Counter()
    for key in sorted(jobs):
        previous, current = before[key], after[key]
        engines = {r["engine"] for _, r in previous + current}
        require(len(engines) == 1 and key.endswith("-" + next(iter(engines))), "Changed engine")
        prior, now = (series[-1][1]["status"] == "observed" for series in (previous, current))
        counts[prior, now] += 1
        if prior == now:
            continue
        row = [group, key, next(iter(engines)), jobs[key].ref]
        for series in (previous, current):
            row.extend(
                [
                    "|".join(str(i) for i, _ in series),
                    "|".join("观察" if r["status"] == "observed" else "失败" for _, r in series),
                ]
            )
        row.extend(["本次取得" if now else "本次未取得", "|".join(jobs[key].expected) or "—"])
        require(
            len(row) == len(HEADER) and all(t and t.isprintable() and t[0] not in "@=+-" for t in row),
            "Invalid export",
        )
        rows.append(row)
    return rows, counts


def produce(dest):
    jobs, ids = archive.definitions(archive.PINS)
    old, before = load("007", ids)
    new, after = load("010", ids)
    require(
        new == jobs == {k: replace(v, number="010") for k, v in old.items()}, "Changed historical definition"
    )
    rows = []
    for group in "CD":
        changed, stats = compare(group, before[group], after[group], jobs)
        rows.extend(changed)
        print(group, stats)
    with dest.open("x", encoding="utf-8", newline="") as stream:
        csv.writer(stream, delimiter="\t", lineterminator="\n").writerows([HEADER, *rows])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    produce(parser.parse_args().output)
