"""Check published FE12 evidence without counting archived or failed cases as new passes."""

from collections import Counter
import json

from fe11_snapshot import CURRENT
from fe12_progress import PROOF, fe11_bytes
from fe12_services import BUILDS, FRONTEND, RUST, HARNESS, CASES, POSITIVE
from matrix import PROGRESS, index, require
from pair_evidence import ENGINES, read_reports


def records(name):
    return read_reports(PROGRESS.with_name(f"frontend-fe12-{name}.jsonl"))


def paired(rows):
    expected = {
        (group, name + "-" + size, engine)
        for group in "ABCD"
        for name in CASES | {POSITIVE, "layout", "recheck-recovery"}
        for size in ("default", "narrow")
        for engine in ENGINES
    }
    summaries = {}
    counts = Counter()
    for row in rows:
        group = row["group"]
        if "case" not in row:
            main = group in "AC"
            require(group not in summaries and group in set("ABCD"), "Duplicate group")
            require(
                row["frontend"] == (CURRENT if main else FRONTEND)
                and row["harness"] == HARNESS
                and row["backend"] == (RUST if group in "CD" else CURRENT)
                and row["manifestSha256"] == BUILDS["AC" if main else "BD"],
                "Wrong candidate",
            )
            summaries[group] = row["counts"]
            continue
        key = (group, row["case"], row["engine"])
        require(key in expected, "Repeated or unknown job")
        expected.remove(key)
        observed = row["status"] == "observed"
        require(
            (observed or row["status"] == "failed") and bool(row.get("checks")) == observed, "Bad verdict"
        )
        counts[group, row["status"]] += 1
    require(not expected and set(summaries) == set("ABCD"), "Incomplete service report")
    for group, total in summaries.items():
        require(total == {k: n for (g, k), n in counts.items() if g == group}, "Wrong service totals")
    return summaries


def peers(rows):
    expected = {(g, e) for g in "ABCD" for e in ENGINES}
    for row in rows:
        g = row["group"]
        key = g, row["engine"]
        require(key in expected, "Missing or duplicate peer run")
        expected.remove(key)
        require(
            row["frontend"] == (CURRENT if g in "AC" else FRONTEND)
            and row["backend"] == (CURRENT if g in "AB" else "f5eb57068b856fe34431e8ff933dda546ebc7971")
            and row["manifest"] == BUILDS["AC" if g in "AC" else "BD"],
            "Different peer build",
        )
        checks = row["checks"]
        require(
            len(checks) == 34
            and checks.count("W22-224") == 3
            and checks.count("W24-792") == 2
            and {"W24-789", "W24-790", "W24-790.menu", "W07-429"} <= set(checks)
            and checks[-2:] == ["FE3.account.scope"] * 2,
            "Incomplete peer assertions",
        )
    require(not expected, "Incomplete peer matrix")
    return len(rows)


def main():
    # pair_evidence.read_reports deliberately projects this path back to FE10.
    progress = index(map(json.loads, PROGRESS.read_bytes().splitlines()))
    before = index(map(json.loads, fe11_bytes(PROGRESS).splitlines()))
    review = index(read_reports(PROGRESS.with_name(PROOF)))
    require(
        all(
            progress[k]["updates"][-1]["evidence"]["stage"] == "FE12.6"
            and progress[k]["updates"][-1]["status"] == row["status"]
            for k, row in review.items()
        ),
        "Stale progress view",
    )
    active = {k for k, v in progress.items() if v["life"] == "生效"}
    links = records("features")
    require(len(index(links)) == 1442 and len(active) == 7152 and len(progress) == 7158, "Wrong inventory")
    require(all(f["target"] == FRONTEND and f["inventoryCommit"] == CURRENT for f in links), "Stale mapping")
    require(
        {k for f in links for k in f["activeW"]} == active
        and {k for f in links for k in f["retiredW"]} == progress.keys() - active,
        "Changed interaction links",
    )
    for feature in links:
        for key in feature["activeW"]:
            require(feature["id"] in progress[key]["features"], "Mismatched W to F")
    header, *rows = records("static")
    old_static = {k for k in active if before[k]["updates"][-1]["status"] == "仅静态核对"}
    require(
        index(rows).keys() == old_static
        and old_static <= review.keys()
        and all(r["checks"] and r["observed"] for r in rows)
        and Counter(r["status"] for r in rows) == header["summary"],
        "Incomplete static follow-up",
    )
    current = Counter(progress[k]["updates"][-1]["status"] for k in active)
    print(
        json.dumps(
            dict(
                inventory=CURRENT,
                product=FRONTEND,
                features=len(links),
                active=len(active),
                appended=len(review),
                current=current,
                pairs=paired(records("pairs")),
                peers=peers(records("peers")),
            ),
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
