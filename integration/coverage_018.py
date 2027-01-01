"""Index explicitly tagged, passing browser actions from 018. Never transfer hits to other versions."""

import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import re

from batch import ROOT, require, read_pins, git
import coverage_index as book
from observations import TAG
from scripts.build.common import digest
from verify_matrix import checked

SOURCE = ROOT / "docs/acceptance/018"
GROUPS = "ABCD"
TABLE = ROOT / "docs/comparison/recheck"
ARCHIVED = "e78a94dccdf8e1f53a43316482bdc9305e57d74a"
BASE = (
    "paired/paired",
    "extras/paired",
    "guard/paired",
    "blank-first/paired",
    "supplement/paired",
    "additional/paired",
    "order-check/paired",
    "catalog-check/paired",
    "pages-python/paired",
    "create-check/paired",
    "create-bound/paired",
    "goal-scope/paired",
    "goal-scope-browsers/paired",
    "goal-identity/paired",
    "goal-identity-browsers/paired",
    "goal-cancel/paired",
    "priority-A",
    "priority-C",
    "priority-controls",
    "priority-order",
    *("upload-" + g for g in GROUPS),
    *("upload-paths-" + g for g in GROUPS),
    "upload-asset-B",
    "upload-console-B",
    "upload-paths-owner",
    "upload-paths-observe",
    "upload-paths-repeat",
)
INCREMENTS = {
    "019": (
        "blank-first/paired",
        "supplement/paired",
        "refresh-retry/paired",
        "additional/paired",
        "order-check/paired",
        "web-paired",
        "web-contrast",
        "web-paging",
        "view-attachments",
        "positions/paired",
    ),
    "020": ("paired/paired", "paging/paired"),
    "021": ("paired/paired",),
    "022": ("paired/paired", "order/paired", "plan/paired"),
    "023": ("order/paired",),
    "024": ("priority/paired", "business/paired"),
    "025": ("business/paired",),
}


def inventory(sha):
    f = book.index(book.domains(sha, "features", "F"), "F")
    w = book.index(book.domains(sha, "interactions", "W"), "W")
    links = book.index(book.jsonlines(sha, book.BOOK + "/mappings/interaction-feature.jsonl"), "W-F")
    book.exact(w, links, "mapping")
    active = {key: links[key]["features"] for key in w if "life" not in w[key]}
    require(all(v and set(v) <= f.keys() for v in active.values()), "Missing owner")
    return f, active


def tags(row, known):
    if row["state"] != "passed":
        return set()
    require(
        type(row["exit"]) is int
        and row["exit"] == 0
        and row["checks"]
        and not row.get("failure")
        and all(row.get(key, True) is True for key in ("assets", "verified", "passed", "basePassed")),
        "Invalid passed receipt",
    )
    tags = set()
    for value in row["checks"]:
        match = TAG.fullmatch(value)
        if match:
            require(match[1] in known, "Unknown ID " + match[1])
            if not value.endswith((".blocked", ".unsupported", ".different", ".gap")):
                tags.add(match[1])
    return tags


def verify_receipt(name, row):
    if row["state"] != "passed":
        return
    if name.startswith("upload-") or name == "view-attachments":
        paths = name.startswith("upload-paths-")
        require(
            row.get("basePassed") is row.get("passed") is row.get("assets") is True
            and (not paths or type(row.get("nodeExit")) is int and row["nodeExit"] == 0)
            and re.fullmatch("[0-9a-f]{64}", row["logSha256" if paths else "traceSha256"]),
            "Missing upload observation",
        )
    else:
        require(
            type(row.get("nodeExit")) is int
            and row["nodeExit"] == 0
            and all(re.fullmatch("[0-9a-f]{64}", row[k]) for k in ("raw", "trace")),
            "Missing browser trace",
        )


def archived(source, names, revision):
    files = {"versions.json", "freeze.json", "reading.json" if source.name == "020" else "matrix.json"}
    for name in names:
        files.add(name + ".jsonl")
        if name.endswith("/paired"):
            files.add(name.removesuffix("/paired") + "/runs.json")
        elif name.startswith(("priority-", "web-")):
            files.add(name.split("-")[0] + "-runs.json")
    for path in sorted(files):
        target = source / path
        require(
            target.resolve() == target
            and target.is_relative_to(source)
            and git(ROOT, "show", revision + ":" + target.relative_to(ROOT).as_posix())
            == target.read_bytes(),
            "Changed archived receipt " + path,
        )


def observations(name, matrix, pins, source):
    folder = source / Path(name).parent
    path = source / (name + ".jsonl")
    rows = [json.loads(line) for line in path.read_bytes().splitlines()]
    require(rows, "Missing input")
    if name.endswith("/paired"):
        runs = checked(folder / "runs.json")
        require(runs["batch"] == matrix["batch"] and runs["pins"] == pins, "Mixed attempts")
        counts = Counter(r["attempt"] for r in rows)
        attempts = list(runs["attempts"].values())
        require(
            counts.keys() == {r["attempt"] for r in attempts}
            and len(counts) == len(attempts)
            and all(r["batch"] == matrix["batch"] and counts[r["attempt"]] == r["count"] for r in attempts),
            "Truncated export",
        )
        for row in rows:
            g = row["group"]
            group = runs["groups"][g]
            require(
                all(group[k] == matrix["groups"][g][k] for k in ("binarySha256", "frontendSha256", "run")),
                "Wrong group",
            )
    else:
        if name.startswith(("priority-", "web-")):
            runs = checked(folder / (name.split("-")[0] + "-runs.json"))
            meta = runs["files"][name + ".jsonl"]
            require(
                runs["pins"] == pins
                and runs["batch"] == matrix["batch"]
                and meta["sha256"] == digest(folder / (name + ".jsonl"))
                and meta["count"] == len(rows)
                and meta["status"] == Counter(r["state"] for r in rows),
                "Priority evidence mismatch",
            )
            if name.startswith("web-"):
                require(runs["matrix"] == digest(folder / "matrix.json"), "Wrong Web matrix")
                expected_rows = Counter(
                    (a["attempt"], a["group"])
                    for a in runs["attempts"].values()
                    if a["file"] == path.name
                    for _ in range(a["count"])
                )
                require(
                    expected_rows == Counter((r["attempt"], r["group"]) for r in rows), "Mixed Web attempts"
                )
                return rows
        expected = name.split("-")[-1]
        for row in rows:
            g = row["group"]
            require(
                row["batch"] == matrix["batch"]
                and g in list(GROUPS)
                and (expected not in list(GROUPS) or g == expected)
                and row["run"] == matrix["groups"][g]["run"],
                "Changed build",
            )
    return rows


def render(names=BASE, version="018"):
    source = SOURCE.parent / version
    revision = {
        "018": ARCHIVED,
        "019": "4edef10809828479aa4c53fe3390d596a00ffeeb",
        "020": "e1be72eb980d812700917ab5a74e9ceff4b889d3",
        "021": "c796a9abaef1379198cc52ceaad19dde43af098d",
        "022": "6c67ed5c6a0d498ed89a501f926b7e4cea3d731b",
        "023": "4e88b053c4a136e9d360b9ea447ed6bae388c358",
        "024": "1d9a091b23cbc18c78835e9f734baf4d9870ec3d",
        "025": "9d75ce37afd20aaf4a66524419605fb74be90b93",
    }[version]
    archived(source, names, revision)
    pins = read_pins(ROOT / ("integration/batches/" + version + ".json"))
    matrix = checked(source / ("reading.json" if version == "020" else "matrix.json"))
    inputs = checked(source / "versions.json")
    frozen = checked(source / "freeze.json")
    require(
        {k: v["commit"] for k, v in inputs["branches"].items()} == pins
        and matrix["batch"] == inputs["batch"] == frozen["batch"]
        and frozen["versions"] == digest(source / "versions.json"),
        "Wrong branch",
    )
    groups = tuple(sorted(matrix["groups"]))
    if version == "020":
        require(matrix["pins"] == pins and groups == ("B", "D") and matrix["partial"] is True, "Wrong subset")
    elif version in ("021", "023"):
        require(
            matrix["branches"] == inputs["branches"]
            and groups == ("B", "D")
            and matrix["partial"] is True
            and all(matrix[k] == v for k, v in frozen.items()),
            f"Wrong {version} subset",
        )
    elif version in ("024", "025"):
        require(
            matrix["branches"] == inputs["branches"]
            and groups == (("A", "B") if version == "024" else ("C", "D"))
            and matrix["kind"] == "incremental"
            and all(matrix[k] == v for k, v in frozen.items()),
            f"Wrong {version} subset",
        )
    else:
        require(matrix["branches"] == inputs["branches"] and groups == tuple(GROUPS), "Wrong full matrix")
    if version == "022":
        require(all(matrix[k] == v for k, v in frozen.items()), "Wrong 022 freeze")
    f, w = inventory(pins["main"])
    known = f.keys() | w.keys()
    priorities = {}
    for code, table, values in [("F", "features", f), ("W", "interactions", w)]:
        with (TABLE / (table + ".tsv")).open() as inp:
            entries = {r[code]: r["补验"] for r in csv.DictReader(inp, delimiter="\t")}
            book.exact(values, entries, "Recheck triage")
            priorities.update(entries)
    refs = defaultdict(set)
    seen = set()
    states = Counter()
    stops = defaultdict(set)
    files = {}
    joint = []
    for name in names:
        files[name] = digest(source / (name + ".jsonl"))
        for i, row in enumerate(observations(name, matrix, pins, source), 1):
            identity = tuple(row[k] for k in ("attempt", "group", "case", "engine", "view"))
            require(identity not in seen and row["group"] in groups, "Repeated input")
            seen.add(identity)
            states[row["state"]] += 1
            verify_receipt(name, row)
            if row["state"] != "passed" and (match := TAG.fullmatch(row.get("failure") or "")):
                require(match[1] in known, "Unknown failure")
                stops[match[1], row["group"]].add(f"{name}#{i}")
            for label in set(row.get("checks", [])) | {row.get("failure")}:
                if label and re.fullmatch(r"[FW]\d+-\d+(?:/\d+)+", label):
                    joint.append([f"{name}#{i}", row["group"], row["state"], label])
            for key in tags(row, known):
                refs[key, row["group"]].add(f"{name}#{i}")
    tables = {}
    stats = {}
    for code, table, values in [("F", "features", f), ("W", "interactions", w)]:
        lines = [
            "\t".join(
                [
                    code,
                    "补验",
                    "归属F",
                    *groups,
                    *("停止" + g for g in groups),
                    *(["关联W"] if code == "F" else []),
                ]
            )
        ]
        owners = defaultdict(list)
        for interaction, features in sorted(w.items()):
            for owner in features:
                owners[owner].append(interaction)
        by_group = {}
        for g in groups:
            missing = [k for k in values if not refs[k, g]]
            by_group[g] = dict(
                partial=len(values) - len(missing),
                absent=len(missing),
                stopped=sum(bool(stops[k, g]) for k in values),
                mixed=sum(bool(stops[k, g] and refs[k, g]) for k in values),
                gaps=dict(Counter(priorities[k] for k in missing)),
            )
            if code == "F":
                by_group[g]["indirect"] = sum(any(refs[item, g] for item in owners[k]) for k in missing)
        for key in sorted(values):
            columns = ["|".join(sorted(index[key, g])) or "—" for index in (refs, stops) for g in groups]
            if code == "F":
                columns.append("|".join(owners[key]) or "—")
            lines.append("\t".join([key, priorities[key], "|".join(w.get(key, [key])), *columns]))
        stats[code] = by_group
        tables[table + ".tsv"] = "\n".join(lines) + "\n"
    report = dict(
        archive=revision,
        batch=matrix["batch"],
        pins=pins,
        features=len(f),
        active=len(w),
        files=files,
        compound=sorted(joint),
        states=dict(states),
        observations=stats,
    )
    tables["coverage.json"] = json.dumps(report, indent=2, sort_keys=True) + "\n"
    return tables


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    cli.add_argument("--check", action="store_true")
    cli.add_argument("--batch", choices=["018", *INCREMENTS], default="018")
    args = cli.parse_args()
    tables = render(INCREMENTS.get(args.batch, BASE), args.batch)
    args.folder.mkdir(parents=True, exist_ok=True)
    for name, value in tables.items():
        output = args.folder / name
        if args.check:
            require(output.read_text() == value, "Changed " + name)
        else:
            with output.open("x") as out:
                out.write(value)
