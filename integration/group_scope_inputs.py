"""Validate the fixed public A/B/C/D inputs before joining their physical line numbers."""

import argparse
from collections import Counter, defaultdict
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from archive_triage import history_records
from baseline_scope import COMPARISON, ENGINES, SCOPES, python_links, read_rows, select_ui
from batch import FE, ROOT, git, read_pins, require
import browser_matrix
from coverage_index import BOOK, cell
from history_results import LEDGER, active_interactions
import observations as obs
from scripts.build.common import digest
from verify_matrix import checked

GROUPS = browser_matrix.ORDER
BATCHES = {"001": obs.ORIGINAL, "007": obs.JOINT}
REFERENCE = COMPARISON / "001"
ARCHIVE_FIELDS = "输入 内核 视口 选取组 Python来源 Rust来源 " + " ".join(f"{g}行 {g}结果" for g in GROUPS)


def definitions(commit):
    features, interactions, _ = obs.definitions(REFERENCE, include_units=False)
    index = {}
    for category, prefix, rows in (("features", "F", features), ("interactions", "W", interactions)):
        original = {}
        for domain in sorted({r[prefix][:3] for r in rows}):
            path = f"{BOOK}/{category}/{domain}.jsonl"
            for n, r in enumerate(map(json.loads, git(ROOT, "show", f"{commit}:{path}").splitlines()), 1):
                code = r["id"]
                require(code.startswith(domain + "-") and code not in original, "Repeated definition")
                original[code] = (path, n, r["name"])
        require(len(rows) == len(original), "Incomplete product definitions")
        for line, r in enumerate(rows, 2):
            code = r[prefix]
            path, n, name = original[code]
            require(cell(name) == r["名称"] and code not in index, "Different product definition")
            index[code] = dict(path=path, line=n, index=line, item=r)
    owners = defaultdict(set)
    for r in interactions:
        if not obs.field(r["替换终点"]):
            for f in obs.field(r["归属F"]):
                owners[f].add(r["W"])
    require(
        len(owners) == 942
        and sum(map(len, owners.values())) == 8388
        and all(set(obs.field(r["生效W"])) == owners.get(r["F"], set()) for r in features),
        "Review current F/W relationships",
    )
    return index


def ui(folder, number, pins, group):
    """Preserve indirect, failed, and transport-only records as well as valid assertions."""
    meta = checked(folder / "summary.json")
    require(
        group in ("A", "B")
        and meta["binding"]["group"] == group
        and meta["partial"] is False
        and meta["through"] == "units"
        and meta["matrixSha256"] == LEDGER,
        "Expected complete history for this Web group",
    )
    active, mapping = active_interactions(number, pins, meta["binding"])
    files = ("attempts.jsonl", "interactions.tsv")
    require(
        all((folder / f).resolve() == folder / f for f in files)
        and meta.get("mapping") == mapping
        and meta["sha256"] == {f: digest(folder / f) for f in files},
        "Wrong or changed Web history",
    )
    attempts = {
        str(i): r for i, r in enumerate(map(json.loads, (folder / files[0]).read_bytes().splitlines()), 1)
    }
    counts = defaultdict(lambda: defaultdict(Counter))
    for n, r in attempts.items():
        require(
            r["number"] == int(n)
            and r["engine"] in ENGINES
            and r["lane"] in ("first", "repeat", "units")
            and type(r["eligible"]) is bool
            and (not r["eligible"] or (r["state"] == "complete" and not r["exceptions"])),
            "Invalid UI attempt",
        )
        stats = counts[r["engine"]][r["lane"]]
        stats.update(r["totals"])
        stats.update(runs=1, eligible=int(r["eligible"]), files=r["files"])
    require(
        dict(counts) == meta["counts"]
        and set(counts) == ENGINES
        and all(d["first"]["files"] == 215 for d in counts.values()),
        "Incomplete UI files or different attempts",
    )
    rows = read_rows(folder / files[1])
    result = select_ui(rows, attempts, active)
    for i, r in enumerate(rows, 2):
        r["行"] = str(i)
        for n in obs.field(r["仅接口组"]):
            require(n in attempts and attempts[n]["engine"] == r["环境"], "Unrelated transport-only group")
        levels = ("直接", "间接", "仅失败或跳过", "触发")
        fields = ("直接组", "有效组", "失败或跳过组", "仅接口组")
        expected = next((v for v, k in zip(levels, fields) if obs.field(r[k])), "未测")
        require(r["观察"] == expected, "Different UI observation level")
    require(
        {s: Counter(x[s]["观察"] for x in result.values()) for s in SCOPES} == meta["observations"],
        "Different UI observations",
    )
    return result


def rebuild(pin_file, source, root, tmp):
    pins = read_pins(pin_file)
    browser_matrix.run(pins, source, tmp / "pairs")
    for g in GROUPS:
        obs.report(
            argparse.Namespace(
                group=g,
                folder=source,
                index=REFERENCE,
                pins=pin_file,
                out=tmp / g,
                partial=False,
                archive=None,
            )
        )
    for key in ("pairs", *GROUPS):
        path = root / ("pairs" if key == "pairs" else "runtime/" + key)
        for entry in (tmp / key).iterdir():
            published = path / entry.name
            require(
                published == published.resolve() and digest(entry) == digest(published),
                f"Different {key} {entry.name}",
            )


def profile_lines(profile_rows, scenarios):
    """Use the file and physical row, not scenario name alone or last success."""
    by_source = {}
    for i, r in enumerate(profile_rows, 2):
        for g in r["已测组"]:
            key = (g, r["来源"], r[g + "行"])
            require(key not in by_source, "Repeated profile pointer")
            by_source[key] = (i, r)
    matched = {}
    for g, rows in scenarios.items():
        for i, r in enumerate(rows, 2):
            key = (g, r["来源"], r["行号"])
            require(key in by_source, "Unpaired scenario")
            line, pair = by_source.pop(key)
            require(
                (r["场景"], r["内核"], r["设备"]) == (pair["场景"], pair["内核"], pair["视口"])
                and (r["结果"] == "通过") == (pair[g + "结果"] == "通过"),
                "Different scenario input or result",
            )
            matched[g, str(i)] = line
    return matched, by_source


def archive_catalog(commit):
    """FE10 uses distinct environment choices even when command arguments are identical."""
    catalog = {}
    for name, lines in history_records(commit):
        for n, task in enumerate(map(json.loads, lines), 1):
            if task["record"] != "pair":
                continue
            backend = task["backend"]
            stem = task["id"].removesuffix("-" + backend)
            require(stem != task["id"] and backend in ("python", "rust"), "Unreviewed input name")
            spec = (task["entry"], tuple(task["args"]), sorted(task.get("env", {}).items()))
            for variant in task["variants"]:
                for engine in variant["engines"]:
                    slot = catalog.setdefault((stem, engine), dict(spec=spec))
                    require(slot["spec"] == spec, "Different args or environment under the same stem")
                    slot[backend] = (task["id"] + "-" + engine, f"{name}:{n}")
    counts = Counter("".join(k for k in ("python", "rust") if k in v) for v in catalog.values())
    require(counts == {"pythonrust": 2271, "python": 285, "rust": 12}, "Review FE10 overlap")
    return catalog


def archive_lines(catalog, histories):
    """A row represents selection only. Backend-specific oracles may deliberately differ."""
    lines = []
    pointers = {}
    for (stem, engine), spec in sorted(catalog.items()):
        groups = ("AB" if "python" in spec else "") + ("CD" if "rust" in spec else "")
        row = [stem, engine, "touch" if "--narrow" in spec["spec"][1] else "desktop", groups]
        row.extend(spec[b][1] if b in spec else "" for b in ("python", "rust"))
        versions = set()
        for group in GROUPS:
            if group not in groups:
                row.extend(["", ""])
                continue
            job = spec["python" if group in "AB" else "rust"][0]
            require(job in histories[group], "Missing exact archived job")
            series = histories[group][job]
            attempts, statuses = [], []
            for n, record in series:
                key = group, str(n)
                require(
                    key not in pointers
                    and record["job"] == job
                    and record["engine"] == engine
                    and record["status"] in ("failed", "observed"),
                    "Different archive input",
                )
                if record.get("version"):
                    versions.add(record["version"])
                pointers[key] = len(lines) + 2
                attempts.append(str(n))
                statuses.append("失败" if record["status"] == "failed" else "观察")
            require(bool(attempts), "Missing archive attempts")
            row.extend([attempts, statuses])
        require(len(versions) <= 1, "Different archive browser versions")
        lines.append(row)
    require(
        len(pointers) == sum(len(seq) for group in histories.values() for seq in group.values()),
        "Extra archived job",
    )
    return lines, pointers


def read_inputs(number):
    source = ROOT / "docs/acceptance" / number
    index = COMPARISON / number
    pin_file = ROOT / f"integration/batches/{number}.json"
    pins = read_pins(pin_file)
    matrix, _ = obs.inputs_for(source, pins)
    require(matrix["batch"] == BATCHES[number], "Wrong batch number")
    files = [
        source / "matrix.json",
        index / "pairs/summary.json",
        index / "units/summary.json",
        *(index / "runtime" / g / "results.json" for g in GROUPS),
        *(index / "ui" / g / "summary.json" for g in "AB"),
    ]
    require(all(f.is_file() and f == f.resolve() for f in files), "Publish complete group indexes first")
    sources = {str(f.relative_to(ROOT)): digest(f) for f in files}
    definitions_by_id = definitions(pins["main"])
    with TemporaryDirectory(prefix="group-scope-") as scratch, redirect_stdout(StringIO()):
        rebuild(pin_file, source, index, Path(scratch))
        refs = python_links(index / "units", pin_file, source)
    require(digest(REFERENCE / "units/python.tsv") == obs.DEFINITIONS["units/python.tsv"], "Wrong unit map")
    profiles = read_rows(index / "pairs/profiles.tsv")
    scenarios, additional, runtime, histories = {}, {}, {}, {}
    for g in GROUPS:
        folder = index / "runtime" / g
        scenarios[g] = read_rows(folder / "scenarios.tsv")
        if number == "007":
            additional[g] = read_rows(folder / "additional.tsv")
        runtime[g] = {}
        for prefix, name in (("F", "features"), ("W", "interactions")):
            for n, r in enumerate(read_rows(folder / (name + ".tsv")), 2):
                code = r[prefix]
                require(definitions_by_id[code]["index"] == n, "Different runtime line")
                runtime[g][code] = r
        require(runtime[g].keys() == definitions_by_id.keys(), "Incomplete group labels")
        # Rebuilt above with observations.archive. Keep every attempt in physical order.
        rows = defaultdict(list)
        jobs = source / ("archive-" + g) / "jobs.jsonl"
        require(
            jobs == jobs.resolve() and digest(jobs) == checked(folder / "results.json")["jobs"],
            "Changed archived jobs",
        )
        with jobs.open() as stream:
            for n, r in enumerate(map(json.loads, stream), 1):
                rows[r["job"]].append((n, r))
        histories[g] = rows
    primary, extra = profile_lines(profiles, scenarios)
    if additional:
        _, unselected = profile_lines(profiles, additional)
        require(
            not (extra.keys() & unselected.keys()) and len(unselected) == len(primary),
            "Wrong additional profiles",
        )
    else:
        require(not extra, "Missing original browser profiles")
    archive, archived = archive_lines(archive_catalog(pins[FE]), histories)
    ui_groups = {g: ui(index / "ui" / g, number, pins, g) for g in "AB"}
    require(all(digest(ROOT / f) == d for f, d in sources.items()), "Inputs changed during aggregation")
    metadata = dict(
        number=number,
        batch=matrix["batch"],
        pins=pins,
        sources=sources,
        definitions=obs.DEFINITIONS,
        runs={g: matrix["groups"][g]["run"] for g in GROUPS},
        profiles={g: len(scenarios[g]) for g in GROUPS},
        additional={g: len(rows) for g, rows in additional.items()},
    )
    return metadata, definitions_by_id, runtime, ui_groups, refs, primary, archived, profiles, archive
