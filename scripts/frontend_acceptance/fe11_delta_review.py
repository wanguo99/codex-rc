"""Recheck the first six product batches against the selected FE11 candidate.

Use FE11_DELTA_COMMIT for all commands in a run. The seventh product batch
has separate scenarios and receives no evidence from this index.

This is an observation index. It never awards a verdict to an F or W.
Only audited fe11_browser --observations files and successful standalone
entries supply UI calls. Service and Python references are review targets.
"""

import argparse
import ast
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import re
import sys

from fe11_browser import CONFLICT, parsed
from fe11_current import changes
from fe11_delta_run import (
    ASSETS,
    COMMIT,
    ENGINES,
    FIRST_INVENTORY,
    EIGHT,
    SIX,
    SEVEN,
    HERE,
    INVENTORY,
    SOURCE,
    build,
    entries,
    frozen_candidate,
    move_root,
    read_lab,
    stamp,
)
from fe11_snapshot import CURRENT, tables
from matrix import BOOK, ROOT, require

FILES = "fa2443bc7f9760e2b93c7eb41cedae61c80814ff993d4aa40ddeb709a36bebab"
INDEX = "da44cd5c315b9b6481d73bdfc4d7bd7b32c6eaa0a36273ae3686624093eb608e"
UI = ("workspace", "supplement", "component")
ALL = ("implementation", *UI, "service", "asgi", "python")
CHROMIUM_ONLY = {"ime": "all", "modes": [570, 573, 587, 588, 589, 590, 594]}
DEVICES = {
    "catalog": "模拟桌面、浅深主题和强制颜色，不含系统无障碍设置与读屏软件。",
    "phone": "浏览器窄屏与触摸模拟，未用真实手机、系统软键盘或读屏软件。",
    "keyboard": "浏览器合成键盘及焦点，外接键盘、辅助功能和读屏顺序未实测。",
    "ime": "组合事件和 Chromium CDP 控件对照，未用实际输入法、候选窗或软键盘。",
    "touch": "浏览器触摸或指针模拟，无真机手势、显示缺口、软键盘或系统旋转。",
    "native": "原生端为合成夹具，未向真实 Codex 会话投递，不证明模型行为或真机结果。",
    "storage": "隔离环境及合成身份，未读写既有会话、个人库或生产数据。",
}


def named(path, field, signature):
    require(stamp(path) == signature, "Review changed " + path.name)
    with path.open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file, delimiter="\t"))
    result = {r[field]: r for r in rows}
    require(len(result) == len(rows), f"Duplicate {field}")
    return result


def requirements(spec):
    """Alias:line*minimum. Repeated calls must reach the specified minimum."""
    result = {}
    for token in spec.split():
        alias, body = token.split(":")
        for term in body.split(","):
            match = re.fullmatch(r"([1-9]\d*)(?:\*([1-9]\d*))?", term)
            require(match, f"Invalid requirement {token}")
            key = alias, int(match[1])
            require(key not in result, f"Repeated reference {key}")
            result[key] = int(match[2] or 1)
    require(result, "No references")
    return result


def python_sites(text):
    lines = set()
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Assert):
            lines.add(node.lineno)
        if isinstance(node, ast.Call):
            fn = node.func
            if (
                isinstance(fn, ast.Name)
                and fn.id == "check"
                or isinstance(fn, ast.Attribute)
                and isinstance(fn.value, ast.Name)
                and fn.value.id == "self"
                and fn.attr.startswith("assert")
            ):
                lines.add(node.lineno)
    return lines


def address(alias, meta):
    # One path has two independently executed versions. Keep the historical
    # move probe separate from the FE11.8 expand probe when checking calls.
    return alias + "/" + meta["path"] if meta["group"] == "service" else meta["path"]


def sources(root, services, files):
    bodies = {}
    for alias, meta in files.items():
        name = meta["path"]
        source = move_root(root) if alias == "move" else services if meta["overlay"] else root
        path = (source / name).resolve()
        require(
            path.is_relative_to(source) and path.is_file() and stamp(path) == meta["sha256"],
            "Check source version " + name,
        )
        if meta["group"] == "service" and not meta["overlay"] and alias != "move":
            require(stamp(services / name) == meta["sha256"], "Changed FE11.8 service source " + name)
        bodies[address(alias, meta)] = path.read_text()
    sites = parsed(root / "frontend", {key: text for key, text in bodies.items() if key.endswith(".mjs")})
    py = {key: python_sites(text) for key, text in bodies.items() if key.endswith(".py")}
    verified = {}
    for alias, meta in files.items():
        name = address(alias, meta)
        lines = bodies[name].splitlines()
        if meta["group"] == "implementation":
            checkable = {
                i for i, s in enumerate(lines, 1) if s.strip() and not s.strip().startswith(("//", "#"))
            }
        elif name in py:
            checkable = py[name]
        else:
            checkable = {int(n) for n, signature in sites[name].items() if signature}
            if meta["group"] == "service":
                checkable.update(i for i, line in enumerate(lines, 1) if line.strip() == "check(")
        verified[alias] = checkable
    return sites, verified


# Both are outside the 14F/50W delta. Their checks are reported separately.
COMPANIONS = {
    "W19-020": dict(
        feature="F18-010",
        observe="切换会话后旧工作计划退出，原按钮收起且未抢焦，弹层清空，没有业务写入。",
        code="desk:1031,1038,1040,1823 navigation:79,82,85 task:78 request:52,82,89,90,95",
        checks="plan:2059,2060,2061,2062,2063 journey:202,206,209,210,213,214,215 lifetime:148,149",
        serviceChecks="",
        limit="H086 仅说明控制读顺序。这里核工作台换会话后的实际 DOM、焦点和写入记录。 另核连接代次替换后计时器失效和整窗卸载中止发送。",
        device="keyboard",
    ),
    "W19-022": dict(
        feature="F18-003",
        observe="替换或清空管理对象后同步清空任务分区。新对象内返回目标时不沿用原计划直达标志。",
        code="desk:1031,1036,1048,2277 navigation:46,47,70,72,73,75,93,94 read:177,178 task:78,100,102",
        checks="readback:118 plan:2061 lifetime:98,99,102,121,124,128,129,132,133",
        serviceChecks="",
        limit="组件核对替换和清空的六个连续快照，工作台另核弹层退出。没有向原生端发请求。 补核分区回读期间无错误正文，失效对象发送废止，迟回不释放后续操作。",
        device="keyboard",
    ),
}


def candidate_files():
    files = named(HERE / "fe11_delta_files.tsv", "alias", FILES)
    if COMMIT != SIX:
        # The only changed input to the index is CSS after line 500.
        # All indexed rules end at line 352. Keep the old file pin intact.
        files["css"]["sha256"] = "1d6c6c4390bbf5f022e9b9cf8fd014142dd1437fad47c24e19f55a8de135bc6b"
    return files


def catalog(root, services):
    require(root != services, "Use a separate FE11.8 source tree")
    book = frozen_candidate(root)
    # Service replays use their archived reviewer modules. The later review
    # tools reconstruct the exact same 60 tables from the next inventory.
    if CURRENT == FIRST_INVENTORY:
        require(INVENTORY == FIRST_INVENTORY, "Use the matching FE11 reviewer")
        delta = changes(book, tables(book))
    else:
        delta = changes(BOOK, tables(BOOK), inventory=FIRST_INVENTORY)
    if COMMIT != SIX:
        all_changes = changes(book, tables(book))
        require(all(all_changes.get(k) == v for k, v in delta.items()), "First six batches changed")
    files = candidate_files()
    items = named(HERE / "fe11_delta_index.tsv", "id", INDEX)
    require(set(items) == set(delta) and items.keys().isdisjoint(COMPANIONS), "Incorrect FE11 scope")
    names_needed = items.keys() | COMPANIONS.keys()
    require(
        set(entries("chromium"))
        == {f["path"] for f in files.values() if f["group"] in UI and f["path"].startswith("scripts/")},
        "Review standalone registry",
    )
    names = {
        row["id"]: row["name"]
        for section in ("features", "interactions")
        for p in (book / section).glob("*.jsonl")
        for row in map(json.loads, p.read_bytes().splitlines())
        if row["id"] in names_needed
    }
    pairs = {
        row["id"]: row["features"]
        for row in map(json.loads, (book / "mappings/interaction-feature.jsonl").read_bytes().splitlines())
        if row["id"] in names_needed
    }
    sites, valid = sources(root, services, files)
    used = defaultdict(set)
    rows, related_checks = [], []
    related_sites = defaultdict(set)
    for key, row in {**items, **COMPANIONS}.items():
        extra = key in COMPANIONS
        if extra:
            require(pairs[key] == [row["feature"]], "Changed companion contract " + key)
        locations = related_sites if extra else used
        groups = defaultdict(dict)
        for field in ("code", "checks"):
            for (alias, line), count in requirements(row[field]).items():
                group = files[alias]["group"]
                require(
                    (field == "code") == (group == "implementation")
                    and group in ALL
                    and (group in UI or count == 1)
                    and line in valid[alias],
                    f"Invalid reference {key} {alias}:{line}",
                )
                groups[group][alias + ":" + str(line)] = count
                locations[group].add((alias, line))
        require(row["observe"] and row["limit"] and any(k in groups for k in UI), key)
        require(
            bool(row["serviceChecks"]) == ("service" in groups)
            and ".gap" not in row["serviceChecks"]
            and ".different" not in row["serviceChecks"],
            "Review positive service markers " + key,
        )
        related = (
            pairs[key]
            if key.startswith("W")
            else sorted(w for w, features in pairs.items() if key in features)
        )
        dest = related_checks if extra else rows
        dest.append(
            dict(
                id=key,
                name=names[key],
                changes=delta.get(key, []),
                related=related,
                observe=row["observe"],
                checks=dict(groups),
                serviceChecks=row["serviceChecks"].split(),
                limit=row["limit"],
                device=DEVICES[row["device"]],
            )
        )
    all_refs = (*used.values(), *related_sites.values())
    require({a for refs in all_refs for a, _ in refs} == set(files), "Unreferenced file")
    return files, sites, rows, {k: len(v) for k, v in used.items()}, related_checks


def valid_digest(value):
    return re.fullmatch("[0-9a-f]{64}", value)


def browser_results(path, files):
    """The upstream reviewer checks raw logs, green TAP, script transforms and partial runs."""
    with path.open(encoding="utf-8") as stream:
        header = json.loads(next(stream))
        require(
            header["record"] == "snapshot"
            and header["inventory"] == INVENTORY
            and header["engine"] in ENGINES
            and header["commit"] == COMMIT
            and header["source"] == SOURCE
            and header["assets"] == ASSETS,
            "Different browser snapshot",
        )
        engine = header["engine"]
        observations, suites = {}, {}
        selected = {
            item["path"]: ("workspace" if item["group"] == "workspace" else "tasks")
            for item in files.values()
            if item["path"].startswith("frontend/tests/")
        }
        for line in stream:
            row = json.loads(line)
            if row.get("record") != "suite":
                continue
            if row["suite"] not in ("workspace", "tasks"):
                continue
            ident = row["id"]
            require(
                ident not in suites
                and valid_digest(row["sha256"])
                and ident == row["sha256"][:16]
                and row["engine"] == engine
                and type(row["tests"]) is int
                and row["tests"] > 0
                and valid_digest(row["logs"]["assertions.jsonl"])
                and valid_digest(row["logs"]["output.log"])
                and row.get("observations")
                and row["assertionLines"] == len(row["observations"]) + len(row.get("ambiguous", [])),
                "Invalid browser manifest or missing --observations",
            )
            suites[ident] = {
                k: row[k] for k in ("suite", "tests", "sha256", "partialOf", "excluded") if k in row
            }
            for site, count in row["observations"].items():
                name, number = site.rsplit(":", 1)
                if name not in selected:
                    continue
                require(
                    row["suite"] == selected[name] and number.isdigit() and type(count) is int and count > 0,
                    "Unexpected browser observation " + site,
                )
                # Independent replays must not be added to reach a loop count.
                if site not in observations or observations[site][0] < count:
                    observations[site] = count, ident
    require(suites, "No audited workspace or tasks evidence")
    return engine, dict(sha256=stamp(path), suites=suites), observations


def collect(root, files, sites, browser, extras):
    manifests = defaultdict(dict)
    data = defaultdict(dict)
    expected = {meta["path"]: meta["sha256"] for meta in files.values() if meta["group"] in UI}
    for path in browser:
        engine, receipt, hits = browser_results(path, files)
        require("browser" not in manifests[engine], "Repeated browser input")
        manifests[engine]["browser"] = receipt
        data[engine].update(hits)
    for lab in extras:
        engine, receipt, hits = read_lab(root, lab, expected, sites)
        require("extra" not in manifests[engine], "Repeated standalone input")
        manifests[engine]["extra"] = receipt
        data[engine].update((ref, (count, receipt["sha256"][:16])) for ref, count in hits.items())
    return dict(manifests), dict(data)


def compare(row, files, inputs):
    checked = {}
    for engine in ENGINES:
        missing, receipts = {}, set()
        applied = 0
        for group in UI:
            for ref, minimum in row["checks"].get(group, {}).items():
                alias, line = ref.split(":")
                if (
                    engine != "chromium"
                    and alias in CHROMIUM_ONLY
                    and (CHROMIUM_ONLY[alias] == "all" or int(line) in CHROMIUM_ONLY[alias])
                ):
                    continue
                path = files[alias]["path"] + ":" + line
                n, ident = inputs.get(engine, {}).get(path, (0, None))
                if n < minimum:
                    missing[ref] = n
                else:
                    receipts.add(ident)
                    applied += 1
        checked[engine] = dict(
            observed=applied, required=applied + len(missing), missing=missing, receipts=sorted(receipts)
        )
    return checked


def table(rows, files, out):
    keys = "id name changes related observe".split()
    writer = csv.DictWriter(
        out,
        fieldnames=keys + list(ALL) + ["serviceChecks", "limit", "device"],
        delimiter="\t",
        lineterminator="\n",
    )
    writer.writeheader()
    for row in rows:
        data = {
            k: " ".join(row[k]) if isinstance(row[k], list) else row[k]
            for k in [*keys, "serviceChecks", "limit", "device"]
        }
        for group, req in row["checks"].items():
            anchors = defaultdict(list)
            for ref, n in req.items():
                alias, line = ref.split(":")
                chromium = alias in CHROMIUM_ONLY and (
                    CHROMIUM_ONLY[alias] == "all" or int(line) in CHROMIUM_ONLY[alias]
                )
                anchors[files[alias]["path"]].append(
                    line + ("*" + str(n) if n > 1 else "") + ("@chromium" if chromium else "")
                )
            data[group] = " ".join(path + ":" + ",".join(lines) for path, lines in anchors.items())
        writer.writerow(data)


# The original four Shift movement expectations remain in the history suite.
# Their conflicts do not enter the 14 F / 50 W scope or count as new defects.
def design_comparisons():
    shifts = {"W19-491": "ArrowLeft", "W19-495": "ArrowRight", "W19-499": "ArrowUp", "W19-503": "ArrowDown"}
    require(set(shifts) == CONFLICT, "Review the legacy Shift expectations")
    return dict(
        currentSizing=["F18-011", "W19-027", "W19-028"],
        historicalMovement=shifts,
        currentApproval="W18-566 可用时优先聚焦同意本次。原展开按钮焦点仅作旧预期对照。",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", type=Path, default=ROOT)
    parser.add_argument("--services", type=Path, default=ROOT, help="FE11.8 service source tree")
    parser.add_argument(
        "--observations", type=Path, action="append", default=[], help="fe11_browser --observations JSONL"
    )
    parser.add_argument(
        "--extra", type=Path, action="append", default=[], help="fe11_delta_run output folder"
    )
    parser.add_argument("--require-ui", action="store_true", help="Error on missing UI calls in any engine")
    parser.add_argument("--table", action="store_true", help="Static source and assertion index only")
    parser.add_argument(
        "--companions", action="store_true", help="With --table, list the two separate historical checks"
    )
    parser.add_argument(
        "--require-companions", action="store_true", help="Error when W19-020/022 calls are missing"
    )
    args = parser.parse_args()
    require(not args.companions or args.table, "Choose --table for companion-only references")
    root = args.candidate.resolve()
    files, sites, rows, counts, companions = catalog(root, args.services.resolve())
    if args.table:
        require(
            not args.require_ui and not args.require_companions and not args.observations and not args.extra,
            "Table contains no run results",
        )
        return table(companions if args.companions else rows, files, sys.stdout)
    if args.observations or args.extra:
        build(root)
    manifests, observations = collect(root, files, sites, args.observations, args.extra)
    header = dict(
        record="index",
        commit=COMMIT,
        inventory=INVENTORY,
        sha256=INDEX,
        files=files,
        distinct=counts,
        runs=manifests,
        uiOnly=list(UI),
        designComparisons=design_comparisons(),
        chromiumOnly=CHROMIUM_ONLY,
    )
    if COMMIT == EIGHT:
        header["movementSource"] = SEVEN
    missing, missing_related = Counter(), Counter()
    header["companions"] = companions
    for row in [*rows, *companions]:
        deficits = missing_related if row["id"] in COMPANIONS else missing
        row["ui"] = compare(row, files, observations)
        for engine, outcome in row["ui"].items():
            if outcome["missing"]:
                deficits[engine] += 1
    index = {
        files[ref.split(":")[0]]["path"] + ":" + ref.split(":")[1]: ref
        for row in [*rows, *companions]
        for group in UI
        for ref in row["checks"].get(group, {})
    }
    header["calls"] = {
        engine: {index[site]: value for site, value in sorted(hits.items()) if site in index}
        for engine, hits in observations.items()
    }
    header["rowsMissingUI"] = dict(missing)
    header["companionsMissingUI"] = dict(missing_related)
    for record in [header, *rows]:
        print(json.dumps(record, ensure_ascii=False, separators=(",", ":")))
    if args.require_companions:
        require(not missing_related, "Missing companion checks")
    if args.require_ui:
        require(
            not missing and not any(v.get("extra", {}).get("failed") for v in manifests.values()),
            "Some UI calls were missing or a standalone entry failed",
        )


if __name__ == "__main__":
    main()
