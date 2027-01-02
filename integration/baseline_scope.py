"""Count A observations by product domain while keeping simulated checks and references separate."""

import argparse
from collections import Counter, defaultdict
from contextlib import redirect_stdout
import csv
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import observations
import unit_index
from batch import ROOT, git, read_pins, require
from coverage_index import table
from history_results import LEDGER, SCOPES, active_interactions
from scripts.build.common import digest
from verify_matrix import checked

COMPARISON = ROOT / "docs/comparison"
ENGINES = set(SCOPES) - {"node"}
W_FIELDS = "总数 联调观察 归档检查 联调或归档检查 归入条件或负例 模拟任一内核 模拟三内核 Node Python参考 归入模拟直接 归入Python参考 无上述依据 联调中止 归档首败关联 归档末败关联"
F_FIELDS = "总数 无生效交互 联调观察 含联调或归档交互 含条件交互 含模拟直接交互 Python参考 无交互且有Python参考 无上述依据 联调中止"


def read_rows(path):
    with path.open(encoding="utf-8", newline="") as src:
        return list(csv.DictReader(src, delimiter="\t"))


def select_ui(rows, attempts, active):
    """Direct means a valid run with the indicated assertion scope, including Node separately."""
    index = defaultdict(dict)
    for row in rows:
        code, scope = row["W"], row["环境"]
        require(code in active and scope in SCOPES and scope not in index[code], "Unexpected UI row")
        direct = set(observations.field(row["直接组"]))
        valid = set(observations.field(row["有效组"]))
        rejected = set(observations.field(row["失败或跳过组"]))
        require(
            direct <= valid and not valid & rejected and bool(direct) == (row["观察"] == "直接"),
            "Invalid assertion links",
        )
        for key in valid | rejected:
            item = attempts.get(key)
            require(
                item is not None
                and item["eligible"] is (key in valid)
                and scope in item["observedLines"]
                and (scope == "node" or item["engine"] == scope),
                "Unknown, invalid or unrelated UI attempt",
            )
        index[code][scope] = row
    require(index.keys() == active and all(set(x) == set(SCOPES) for x in index.values()), "UI rows missing")
    return index


def ui_history(folder, number, pins):
    meta = checked(folder / "summary.json")
    binding = meta["binding"]
    require(
        binding["group"] == "A"
        and meta["through"] == "units"
        and meta["partial"] is False
        and meta["matrixSha256"] == LEDGER,
        "Expected complete A history",
    )
    active, mapping = active_interactions(number, pins, binding)
    require(meta.get("mapping") == mapping, "Wrong UI definitions")
    names = ("attempts.jsonl", "interactions.tsv")
    require(meta["sha256"] == {name: digest(folder / name) for name in names}, "Changed UI evidence")
    with (folder / names[0]).open() as src:
        attempts = {str(n): json.loads(line) for n, line in enumerate(src, 1)}
    require(all(r["number"] == int(n) for n, r in attempts.items()), "Changed UI line numbers")
    ui = select_ui(read_rows(folder / names[1]), attempts, active)
    counts = {s: dict(Counter(v[s]["观察"] for v in ui.values())) for s in SCOPES}
    require(counts == meta["observations"], "Different UI observation counts")
    return ui


def runtime(folder, pins, source):
    # Regenerate from the public scenario and archive receipts before counting.
    with TemporaryDirectory() as path:
        out = Path(path) / "recomputed"
        options = argparse.Namespace(
            group="A",
            folder=source,
            index=COMPARISON / "001",
            out=out,
            pins=pins,
            partial=False,
            archive=None,
        )
        with redirect_stdout(StringIO()):
            observations.report(options)
        for entry in out.iterdir():
            require(digest(entry) == digest(folder / entry.name), "Changed runtime index")
    return {
        r[key]: r
        for key, name in (("W", "interactions"), ("F", "features"))
        for r in read_rows(folder / (name + ".tsv"))
    }


def classify_w(row, ui, python):
    active = {s for s, item in ui.items() if item["观察"] == "直接"}
    browser = row["联调观察"] != "—"
    archive = row["归档检查"] != "—"
    joint = browser or archive
    conditional = not joint and row["条件或负例"] != "—"
    other = not joint and not conditional
    return {
        "总数": True,
        "联调观察": browser,
        "归档检查": archive,
        "联调或归档检查": joint,
        "归入条件或负例": conditional,
        "模拟任一内核": bool(active & ENGINES),
        "模拟三内核": ENGINES <= active,
        "Node": "node" in active,
        "Python参考": python,
        "归入模拟直接": other and bool(active),
        "归入Python参考": other and not active and python,
        "无上述依据": other and not active and not python,
        "联调中止": row["联调中止标签"] != "—",
        "归档首败关联": row["归档首轮失败关联"] != "—",
        "归档末败关联": row["归档末轮失败关联"] != "—",
    }


def classify_f(row, related, python):
    browser = row["联调观察"] != "—"
    linked = any(w["联调或归档检查"] for w in related)
    conditional = any(w["归入条件或负例"] for w in related)
    simulated = any(w["模拟任一内核"] or w["Node"] for w in related)
    return {
        "总数": True,
        "无生效交互": not related,
        "联调观察": browser,
        "含联调或归档交互": linked,
        "含条件交互": conditional,
        "含模拟直接交互": simulated,
        "Python参考": python,
        "无交互且有Python参考": not related and python,
        "无上述依据": not any((browser, linked, conditional, simulated, python)),
        "联调中止": row["联调中止标签"] != "—",
    }


def by_domain(labels, facts, fields):
    counts = defaultdict(Counter)
    for key, item in facts.items():
        require(item.keys() == set(fields.split()) and key[:3] in labels, "Unknown field or domain")
        counts[key[:3]].update(item)
        counts["合计"].update(item)
    for code, name in [*labels.items(), ("合计", "全部领域")]:
        yield [code, name, *(str(counts[code][k]) for k in fields.split())]


def python_links(folder, pins, source):
    # Equal source trees do not provide test results. Rebuild the links with this batch's receipts.
    if pins.name == "010.json":
        import candidate_units as driver
    else:
        driver = unit_index
    with TemporaryDirectory() as path:
        out = Path(path) / "units"
        with redirect_stdout(StringIO()):
            driver.report(argparse.Namespace(pins=pins, acceptance=source, out=out))
        require(digest(out / "summary.json") == digest(folder / "summary.json"), "Changed Python index")
        require(
            digest(out / "python.tsv") == observations.DEFINITIONS["units/python.tsv"],
            "Wrong reference names",
        )
        return observations.tests(read_rows(out / "python.tsv"))


def summarize(number, output=None, lookup=None):
    index = COMPARISON / number
    accept = ROOT / "docs/acceptance" / number
    pin_file = ROOT / f"integration/batches/{number}.json"
    pins = read_pins(pin_file)
    features, interactions, _ = observations.definitions(COMPARISON / "001", include_units=False)
    labels = json.loads(git(ROOT, "show", f"{pins['main']}:docs/product-inventory/domains.json"))
    ui = ui_history(index / "ui/A", number, pins)
    data = runtime(index / "runtime/A", pin_file, accept)
    refs = python_links(index / "units", pin_file, accept)
    items = {r["W"]: r for r in interactions} | {r["F"]: r for r in features}
    require(items.keys() == data.keys(), "Different active or retired identifiers")
    ws = {w: classify_w(data[w], details, bool(refs[w]["通过"])) for w, details in ui.items()}
    fs = {
        f: classify_f(data[f], [ws[w] for w in observations.field(items[f]["生效W"])], bool(refs[f]["通过"]))
        for f in (r["F"] for r in features)
    }
    if lookup:
        require(lookup in items, "Unknown reference")
        row = items[lookup]
        entry = dict(
            name=row["名称"],
            runtime=data[lookup],
            ui=ui.get(lookup),
            python={k: sorted(v) for k, v in refs[lookup].items() if v},
        )
        if lookup in fs:
            entry["interactions"] = observations.field(row["生效W"])
        print(json.dumps(entry, indent=2, ensure_ascii=False, sort_keys=True))
        return
    output.mkdir()
    paths = ("runtime/A/results.json", "ui/A/summary.json", "units/summary.json")
    summary = {
        "batch": checked(accept / "matrix.json")["batch"],
        "group": "A",
        "sources": {p: digest(index / p) for p in paths},
    }
    for name, facts, fields in (("features", fs, F_FIELDS), ("interactions", ws, W_FIELDS)):
        rows = list(by_domain(labels[name], facts, fields))
        table(output / (name + ".tsv"), "编号 领域 " + fields, rows)
        summary[name] = dict(zip(fields.split(), map(int, rows[-1][2:]), strict=True))
        print(name, summary[name])
    (output / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("number", choices=("001", "007", "010"))
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--out", type=Path)
    action.add_argument("--lookup")
    args = parser.parse_args()
    summarize(args.number, args.out, args.lookup)
