"""Check paired Python-backend archives and the evidence available for each active Web item."""

import argparse
from collections import Counter
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import baseline_scope as baseline
from batch import ROOT, git, read_pins, require
from candidate_controls import bound
from coverage_index import table
from group_scope_inputs import ui
import observations as obs
from scripts.build.common import digest


def references(folder, pins, source):
    if pins.name == "010.json":
        import candidate_units

        return bound(baseline.python_links, unit_index=candidate_units)(folder, pins, source)
    return baseline.python_links(folder, pins, source)


def compare(archives):
    require(set(archives) == set("AB") and archives["A"].keys() == archives["B"].keys(), "Unpaired inputs")
    counts = Counter()
    for key in archives["A"]:
        for phase, offset in [("首轮", 0), ("末轮", -1)]:
            pair = []
            for g in "AB":
                chain = archives[g][key]
                require(
                    chain
                    and all(x["status"] in {"failed", "observed"} for x in chain)
                    and (len(chain) >= 2 or chain[0]["status"] == "observed"),
                    "Missing original or replay",
                )
                pair.append(chain[offset]["status"] == "observed")
            counts[
                phase
                + {
                    (True, True): "均有观察",
                    (False, True): "仅B有观察",
                    (True, False): "仅A有观察",
                    (False, False): "均未取得",
                }[tuple(pair)]
            ] += 1
    return dict(counts)


def observed(source, index, pin_file, group):
    with TemporaryDirectory() as tmp, redirect_stdout(StringIO()):
        out = Path(tmp) / "runtime"
        obs.report(
            argparse.Namespace(
                group=group,
                folder=source,
                index=baseline.COMPARISON / "001",
                pins=pin_file,
                out=out,
                partial=False,
                archive=None,
            )
        )
        folder = index / "runtime" / group
        for f in out.iterdir():
            require(digest(f) == digest(folder / f.name), "Different public runtime index")
    return {
        r[key]: r
        for key, name in (("W", "interactions"), ("F", "features"))
        for r in baseline.read_rows(folder / (name + ".tsv"))
    }


def report(number, output):
    index = baseline.COMPARISON / number
    source = ROOT / "docs/acceptance" / number
    pin_file = ROOT / f"integration/batches/{number}.json"
    pins = read_pins(pin_file)
    matrix, _ = obs.inputs_for(source, pins)
    require(matrix["batch"] == obs.NUMBERS[number], "Wrong matrix")
    labels = json.loads(git(ROOT, "show", pins["main"] + ":docs/product-inventory/domains.json"))
    features, interactions, _ = obs.definitions(baseline.COMPARISON / "001", include_units=False)
    keys = {x["W"] for x in interactions}
    active = {x["W"] for x in interactions if not obs.field(x["替换终点"])}
    refs = references(index / "units", pin_file, source)
    summary = dict(
        batch=matrix["batch"], active=len(active), retired=len(keys - active), sources={}, groups={}
    )
    archives = {}
    direct = {}
    files = {}
    for g in "AB":
        folder = index / "runtime" / g
        runtime = observed(source, index, pin_file, g)
        detail = ui(index / "ui" / g, number, pins, g)
        require(set(detail) == active and set(runtime) == keys | {x["F"] for x in features}, "Missing inputs")
        archives[g] = {}
        for raw in (source / f"archive-{g}/jobs.jsonl").read_bytes().splitlines():
            job = json.loads(raw)
            archives[g].setdefault(job["job"], []).append(job)
        require(len(archives[g]) == 2556, "Wrong historical input count")
        for path in (
            folder / "results.json",
            index / "ui" / g / "summary.json",
            source / f"archive-{g}/summary.json",
            index / "units/summary.json",
            source / "matrix.json",
        ):
            summary["sources"][str(path.relative_to(ROOT))] = digest(path)
        ws = {
            w: baseline.classify_w(runtime[w], details, bool(refs[w]["通过"]))
            for w, details in detail.items()
        }
        fs = {
            r["F"]: baseline.classify_f(
                runtime[r["F"]],
                [ws[w] for w in obs.field(r["生效W"])],
                bool(refs[r["F"]]["通过"]),
            )
            for r in features
        }
        direct[g] = {w for w in ws if ws[w]["联调或归档检查"]}
        summary["groups"][g] = {}
        for name, facts, fields in [
            ("features", fs, baseline.F_FIELDS),
            ("interactions", ws, baseline.W_FIELDS),
        ]:
            rows = list(baseline.by_domain(labels[name], facts, fields))
            summary["groups"][g][name] = dict(zip(fields.split(), map(int, rows[-1][2:]), strict=True))
            files.setdefault(name, []).extend([[g, *r] for r in rows])
    summary["archives"] = compare(archives)
    a, b = direct["A"], direct["B"]
    summary["direct"] = dict(both=len(a & b), onlyA=len(a - b), onlyB=len(b - a), neither=len(active - a - b))
    output.mkdir()
    for name, fields in [("features", baseline.F_FIELDS), ("interactions", baseline.W_FIELDS)]:
        table(output / (name + ".tsv"), "组 编号 领域 " + fields, files[name])
    with (output / "summary.json").open("x") as f:
        print(json.dumps(summary, ensure_ascii=False, sort_keys=True, indent=2), file=f)
    print(summary["archives"], summary["direct"])


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("number", choices=obs.NUMBERS)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    report(args.number, args.output)
