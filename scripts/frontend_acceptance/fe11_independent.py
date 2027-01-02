"""Audit independent F entries. A result describes one check, never an entire feature."""

import argparse
import ast
import csv
import json
import os
import re
import shutil
import subprocess
import sys
from collections import Counter
from functools import cache
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from fe11_browser import green_tap, parsed
from fe11_feature_sites import independent_sites
from fe11_snapshot import CURRENT, LIVE, inventory_digest
from matrix import BOOK, ROOT, index, require
from run_browser import digest


HERE = Path(__file__).resolve().parent
MAP = HERE / "fe11_independent.tsv"
MAP_SHA = "4fc244c652eb2333ba55c6ad4254cb871a58b2177d7abcdc80e8c7a873aba1c9"
CALLS_SHA = "9db831ed6fff38700fb7a08d7de589d7c3fb97874925472d2df46c841b5bd343"
GROUPS = "scripts/frontend_acceptance/fe11_build_feature_groups.mjs"
GROUPS_SHA = "7469704cfcb88dc4d4166eb975672d16d4ac83525b17fbcd242c36ec1fa5811c"
SYNC = "scripts/frontend_acceptance/fe11_build_feature_sync.mjs"
SYNC_SHA = "db078fa2d8f7d79671996651754a8c5741f43dfc3d56eb466b19bebf0adbac40"
EXTRA = {"groups": GROUPS, "sync": SYNC}
SERVICE_SHA = "e347cd4081c25c024c90e0c78bb0f591b5882e8bccd60f55ccb3a5b734843f2b"
BACKEND_SHA = "c541920b25b6c6cd6ebdd22078bc518a74f07c2039a4b270c00de5d596476cb9"
PYTHON = {
    "A": ("6f3b420c751b215912bb351b1d80413ee3fc3d297a73d988e8061af313068b9a", 1011),
    "B": ("dba18ebc328933e4ff7c5e53fc639d8ebb3782006efeecc992d23097d12c282e", 1015),
}
ENGINES = ("chromium", "firefox", "webkit")
TITLES = {
    "sync": "cee828af4c0483a0ed223b0be8b13ea03edb5c431f9f4f51b547d1bc55cb106d",
    "groups": "46ca45b9c425341adca1cb26958d105d275d1d52f4aee7dd6f32b25920cf6307",
    "build": "dadce60344d4189a634431f453af1b57c99689499bfb7f511983066800725a46",
    "identity": "98d459bdb338bedc82db5f283e5e6d0ac1aad3965f82886301a603245fb36015",
}
PROBES = {
    "scripts/frontend_acceptance/fe11_build_features.mjs": "build",
    "frontend/tests/build-contracts.mjs": "build",
    "scripts/frontend_acceptance/fe11_identity_features.mjs": "identity",
}
MINIMUM = {
    "frontend/tests/workspace/connection-diagnostics.mjs:49": 21,
    "frontend/tests/workspace/connection-diagnostics.mjs:56": 21,
    "frontend/tests/workspace/reading.mjs:699": 2,
    **{f"frontend/tests/live-transcript.mjs:{n}": 2 for n in (270, 277, 278)},
}


def read(pattern):
    return index(
        json.loads(line) for path in sorted(BOOK.glob(pattern)) for line in path.read_bytes().splitlines()
    )


def locations(features, independent, frontend):
    def lines(path):
        return (frontend / path.removeprefix("frontend/")).read_text().splitlines()

    sites = independent_sites(features, independent, lines)
    return {k: f"{site['path']}:{site['lines'][0]}" for k, site in sites.items()}


def checks(refs):
    for group in refs.split()[1:]:
        path, numbers = group.split(":")
        yield path, [int(n) for n in numbers.split(",")]


def web_sites(rows, frontend):
    files = {
        p: (frontend / p.removeprefix("frontend/") if p.startswith("frontend/") else ROOT / p).read_text()
        for row in rows.values()
        for p, _ in checks(row["web"])
    }
    calls = parsed(frontend, files)
    signature = sha256()
    for path in sorted(PROBES):
        signature.update(files[path].encode())
    out = {}
    for key, row in rows.items():
        out[key] = []
        for path, numbers in checks(row["web"]):
            # Historical snapshots predate additional cases. Match only the reviewed file bytes.
            if (
                path == "frontend/tests/domain.mjs"
                and sha256(files[path].encode()).hexdigest()
                == "1dfd66a0ef9592a36d54f68aa66d2421a797e86398987f1bdaced7b820e170f4"
            ):
                numbers = [n - 7 for n in numbers]
            if (
                path == "frontend/tests/http-transport.mjs"
                and sha256(files[path].encode()).hexdigest()
                == "693e9ad558033c6fb4ec09adfc74cff9ec170632899b08fc68cf8d386f33372d"
            ):
                numbers = [n - 54 for n in numbers]
            if (
                path == "frontend/tests/interaction-state.mjs"
                and sha256(files[path].encode()).hexdigest()
                == "3f7272ea92e5d9ee96065288080b9fbfc3deeef3437dec8370c75d31771a8412"
            ):
                numbers = [n - 7 for n in numbers]
            if (
                path == "frontend/tests/session-list-store.mjs"
                and sha256(files[path].encode()).hexdigest()
                == "8720eabbf4945af51abb27ae4a3438061e7229a1a4b7dcd0ec468fca5378221c"
            ):
                require(key == "F09-014" and numbers == [2201, 2214], "Review previous cursor checks")
                numbers = [2146, 2159]
            for n in numbers:
                value = calls[path].get(str(n))
                require(value, f"{key} needs a single result assertion at {path}:{n}")
                signature.update(value.encode())
                out[key].append(f"{path}:{n}")
    require(
        signature.hexdigest() == CALLS_SHA,
        "Review changes to selected JS assertions or probe sources " + signature.hexdigest(),
    )
    return out


def group_sites(frontend):
    # Keep the original build and identity probe signatures valid for archived runs.
    source = (ROOT / GROUPS).read_bytes()
    require(sha256(source).hexdigest() == GROUPS_SHA, "Review group probe")
    calls = parsed(frontend, {GROUPS: source.decode()})[GROUPS]
    require(sorted(map(int, calls)) == list(range(17, 22)), "Review group assertions")
    return [f"{GROUPS}:{n}" for n in sorted(map(int, calls))]


def sync_sites(frontend):
    sites = {"F24-138": [18, 19, 20, 30, 31, 32], "F24-098": [46, 47, 48, 49, 52]}
    source = (ROOT / SYNC).read_bytes()
    require(sha256(source).hexdigest() == SYNC_SHA, "Review sync probe")
    calls = parsed(frontend, {SYNC: source.decode()})[SYNC]
    expected = [n for group in sites.values() for n in group]
    require(sorted(map(int, calls)) == expected, "Review sync assertions")
    return {key: [f"{SYNC}:{n}" for n in group] for key, group in sites.items()}


def python_log(text, total, skipped):
    footer = f"OK (skipped={skipped})" if skipped else "OK"
    end = re.search(r"\n-{70}\nRan (\d+) tests in [\d.]+s\n\n" + re.escape(footer) + r"\n?\Z", text)
    require(end and end[1] == str(total), "Incomplete Python run")
    tests = list(re.finditer(r"^(test_\w+) \(((?:\w+\.)+)(\w+)\)(?:\n[^\n]+)? \.\.\. ", text, re.M))
    results = {}
    for test, stop in zip(tests, [x.start() for x in tests[1:]] + [end.start()], strict=True):
        name = test[2] + test[3]
        require(test[1] == test[3] and name not in results, "Invalid or duplicate Python method")
        body = text[test.end() : stop]
        ok = bool(re.search(r"(?:^|\n)ok\s*\Z", body))
        require(
            ok != body.startswith("skipped ") and not re.search(r"^(FAIL|ERROR)$", body, re.M),
            "Unknown outcome",
        )
        results[name] = ok
    require(len(results) == total and sum(results.values()) == total - skipped, "Tally mismatch")
    return results


@cache
def methods(path):
    result = {}
    for cls in ast.parse(path.read_text()).body:
        if isinstance(cls, ast.ClassDef):
            d = {}
            for parent in reversed(cls.bases):
                d.update(result.get(getattr(parent, "id", None), {}))
            d.update((n.name, n) for n in cls.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)))
            result[cls.name] = d
    return result


def assertion_lines(group, name):
    """Only the named method and its explicit self.helper() calls, including local base classes."""
    pending = [name]
    seen = set()
    out = set()
    while pending:
        method = pending.pop()
        if method in seen:
            continue
        seen.add(method)
        for node in ast.walk(group[method]):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
                continue
            fn = node.func
            if fn.attr.startswith("assert"):
                out.add(node.lineno)
            elif isinstance(fn.value, ast.Name) and fn.value.id == "self" and fn.attr in group:
                pending.append(fn.attr)
    return out


def python_digest(root, folder):
    h = sha256()
    for path in sorted((root / folder).rglob("*.py")):
        h.update(path.relative_to(root).as_posix().encode() + b"\0" + sha256(path.read_bytes()).digest())
    return h.hexdigest()


def service_sites(runs, missing):
    """Run supplemental service checks independently of browser and historical U evidence."""
    source = HERE / "fe11_independent_services.py"
    require(sha256(source.read_bytes()).hexdigest() == SERVICE_SHA, "Review service probes")
    require(set(runs) == {"A", "B"} and all(p for _, p, _ in runs.values()), "Supply Python A and B")
    cases = set()
    sites = {}
    for cls, group in methods(source).items():
        for name in group:
            if not name.startswith("test_"):
                continue
            method = f"__main__.{cls}.{name}"
            cases.add(method)
            for token in re.findall(r"F\d{2}_\d{3}", name):
                key = token.replace("_", "-")
                lines = assertion_lines(group, name)
                if key == "F11-002":
                    lines = {56, 60, 62, 66, 67, 69, 93, 94, 103, 115, 116}
                if key == "F11-006":
                    lines = {72, 73, 79, 85, 86, 93, 94, 100, 101, 104, 121, 122}
                require(key not in sites and lines and lines <= assertion_lines(group, name), key)
                sites[key] = dict(method=method, lines=sorted(lines))
    require(len(cases) == 6 and set(sites) == missing, "Review service coverage")
    for label, (root, _, info) in runs.items():
        root = root.resolve()
        require(python_digest(root, "backend") == BACKEND_SHA, f"Review {label} backend")
        with TemporaryDirectory() as work:
            paths = os.pathsep.join(str(root / folder) for folder in ("backend", "tests"))
            raw = subprocess.check_output(
                [sys.executable, "-B", str(source), "-v"],
                cwd=work,
                env={**os.environ, "PYTHONPATH": paths, "TMPDIR": work},
                stderr=subprocess.STDOUT,
                timeout=120,
            )
        require(python_log(raw.decode(), 6, 0).keys() == cases, f"Missing service check {label}")
        info["services"] = dict(
            tests=len(cases),
            source=source.relative_to(ROOT).as_posix(),
            sha256=SERVICE_SHA,
            backendSha256=BACKEND_SHA,
            logSha256=sha256(raw).hexdigest(),
        )
    return sites


def python_runs(args):
    runs = {}
    for label, (expected, total) in PYTHON.items():
        source, log = getattr(args, "source_" + label.lower()), getattr(args, "python_" + label.lower())
        require(bool(source) == bool(log), f"Pair Python {label} log and source")
        root = source or ROOT
        if not source and label == "A":
            continue
        require(python_digest(root, "tests") == expected, f"Review Python {label} source")
        info = {"testsSha256": expected}
        passed = {}
        if log:
            raw = log.read_bytes()
            passed = python_log(raw.decode(), total, 9)
            info.update(logSha256=sha256(raw).hexdigest(), tests=total, skipped=9)
        runs[label] = (root, passed, info)
    return runs


def unit_sites(item, units, runs):
    result = []
    for uid, lines in checks(item):
        test = units[uid]
        path = test["source"].split(":")[0]
        cls, method = test["test"].split(".")
        name = Path(path).stem + "." + test["test"]
        canonical = methods(ROOT / path)[cls][method]
        match = {"unit": uid, "method": name, "locations": {}, "methodPassed": []}
        for label, (root, passed, _) in runs.items():
            group = methods(root / path)[cls]
            source = group[method]
            require(ast.dump(source) == ast.dump(canonical), f"Review {uid} method")
            moved = [n + source.lineno - canonical.lineno for n in lines]
            require(set(moved) <= assertion_lines(group, method), f"Unrelated {uid} assertions")
            match["locations"][label] = path + ":" + ",".join(map(str, moved))
            if passed:
                require(name in passed, f"Absent {uid} method")
                if passed[name]:
                    match["methodPassed"].append(label)
        result.append(match)
    return result


def observation_batches(paths, stamp, active):
    result = {}
    for path in paths:
        raw = path.read_bytes()
        header, *rows = map(json.loads, raw.splitlines())
        engine = header["engine"]
        require(
            header["record"] == "snapshot" and engine in ENGINES and engine not in result,
            "Duplicate or unknown engine",
        )
        require(all(header[k] == v for k, v in stamp.items()), "Browser snapshot mismatch")
        require(
            index(r for r in rows if not r.get("record")).keys() == active.keys(), "Incomplete browser export"
        )
        runs = index(r for r in rows if r.get("record") == "suite")
        require(runs, "Missing browser suites")
        for key, row in runs.items():
            require(
                row["engine"] == engine
                and re.fullmatch("[a-f0-9]{64}", row["sha256"])
                and row["sha256"][:16] == key,
                "Invalid suite",
            )
            require(
                any(
                    type(row.get(k)) is int and row[k] > 0
                    for k in ("tests", "markers", "children", "viewports")
                ),
                "No completion",
            )
            values = row.get("observations")
            excluded = row.get("ambiguous", [])
            require(
                isinstance(values, dict)
                and not values.keys() & set(excluded)
                and len(values) + len(excluded) == row["assertionLines"],
                "Use --observations",
            )
            require(all(type(n) is int and n > 0 for n in values.values()), "Invalid observations")
        result[engine] = (sha256(raw).hexdigest(), runs)
    return result


def web_hits(refs, batches):
    # Require the loop to run in a single suite. Do not add together unrelated hits.
    observed = {}
    for engine, (_, runs) in batches.items():
        accepted = {}
        for key, run in runs.items():
            for site in refs:
                n = run["observations"].get(site, 0)
                if n >= MINIMUM.get(site, 1):
                    accepted.setdefault(site, []).append([key, n])
        if accepted:
            observed[engine] = accepted
    return observed


def probe_summary(kind, text):
    n = green_tap(text)
    titles = re.findall(r"^# Subtest: (.*)$", text, re.M)
    require(sha256("\n".join(titles).encode()).hexdigest() == TITLES[kind], "Review probe titles")
    return {"tests": n, "sha256": sha256(text.encode()).hexdigest()}


def probe(frontend, job):
    kind = "identity" if job in ENGINES else job
    args = ["node"]
    if kind == "build":
        args.append("--experimental-strip-types")
    (ROOT / ".local").mkdir(exist_ok=True)
    with TemporaryDirectory(dir=ROOT / ".local") as d:
        work = Path(d)
        (work / "frontend").symlink_to(frontend, target_is_directory=True)
        path = work / EXTRA.get(kind, f"scripts/frontend_acceptance/fe11_{kind}_features.mjs")
        path.parent.mkdir(parents=True)
        shutil.copyfile(HERE / path.name, path)
        env = {**os.environ, "TMPDIR": d, "PLAYWRIGHT_BROWSER": job}
        for name in ("PLAYWRIGHT_BROWSER_EXECUTABLE", "PLAYWRIGHT_CHROMIUM_EXECUTABLE"):
            env.pop(name, None)
        text = subprocess.check_output(
            [*args, "--test", path],
            cwd=work,
            text=True,
            env=env,
        )
        result = probe_summary(kind, text)
        if kind == "build" or kind in EXTRA:
            result["graph"] = sha256((frontend / ".vite/budget-graph.json").read_bytes()).hexdigest()
        return result


def linked(row):
    previous = row.get("previous", row)
    return {v for k in ("assertions", "driver", "conditions") for v in previous.get(k, [])}


def review(args):
    require(
        inventory_digest(BOOK) == LIVE and sha256(MAP.read_bytes()).hexdigest() == MAP_SHA,
        "Review map or inventory",
    )
    with MAP.open() as stream:
        rows = index(csv.DictReader(stream, delimiter="\t"))
    frontend = args.frontend.resolve()
    features = read("features/F*.jsonl")
    active = read("mappings/interaction-feature.jsonl")
    entries = locations(features, read("mappings/independent.jsonl"), frontend)
    require(
        rows.keys() == entries.keys() and not any(rows.keys() & set(r["features"]) for r in active.values()),
        "Review independent set",
    )
    web = web_sites(rows, frontend)
    require(len(set(args.probe) & EXTRA.keys()) <= 1, "Choose the matching editor build")
    if "groups" in args.probe:
        web["F24-138"].extend(group_sites(frontend))
    if "sync" in args.probe:
        for key, refs in sync_sites(frontend).items():
            web[key].extend(refs)
    probe_kinds = {**PROBES, **{path: kind for kind, path in EXTRA.items()}}
    acceptance = read("acceptance/feature.jsonl")
    overlap = {}
    for key, value in read("acceptance/interaction.jsonl").items():
        if "follow" not in value:
            for v in linked(value):
                overlap.setdefault(v, []).append(key)
    units = read("evidence/runtime/python.jsonl")
    python = python_runs(args)
    missing = {key for key, row in rows.items() if row["unit"] == row["web"] == "-"}
    services = service_sites(python, missing) if args.services else {}
    require(
        not (args.browser or args.probe)
        or re.fullmatch("[a-f0-9]{40}", args.commit)
        and (frontend / "dist/index.html").is_file(),
        "Supply --commit and a built snapshot",
    )
    stamp = dict(
        commit=args.commit,
        inventory=CURRENT,
        snapshot=digest(frontend),
        source=digest(frontend / "src"),
        assets=digest(frontend / "dist"),
    )
    batches = observation_batches(args.browser, stamp, active)
    require(len(set(args.probe)) == len(args.probe), "Duplicate probe")
    probes = {job: probe(frontend, job) for job in args.probe}
    require(not probes or digest(frontend) == stamp["snapshot"], "Probe modified candidate")
    output = []
    for key, row in rows.items():
        item = acceptance[key]
        previous = item.get("previous", item)
        refs = web[key]
        sites = unit_sites(row["unit"], units, python)
        observed = web_hits(refs, batches)
        record = dict(
            id=key,
            name=features[key]["name"],
            scope=row["scope"],
            entry=entries[key],
            historicalScope=item["scope"],
            web=row["web"].split()[0],
            webResult=row["webResult"],
            webSites=refs,
            observed=observed,
            probeTitles=[
                job
                for job in probes
                if any(
                    probe_kinds.get(ref.split(":")[0]) == ("identity" if job in ENGINES else job)
                    for ref in refs
                )
            ],
            unit=row["unit"].split()[0],
            unitResult=row["unitResult"],
            unitSites=sites,
            remaining=row["remaining"],
        )
        shared = {v: overlap[v] for v in sorted(linked(item)) if v in overlap}
        added = sorted({u["unit"] for u in sites} - set(previous.get("unit", [])))
        if key == "F24-138" and "groups" in probes:
            record["groupResult"] = "资源图中偏好模块随工作台载入，问题编辑器单独按需载入。"
        if "sync" in probes and key == "F24-138":
            record["groupResult"] = "资源图中偏好模块和问题控件随工作台载入，未进入登录资源。"
        if "sync" in probes and key == "F24-098":
            record["gzipResult"] = "逐件解压核对大资源并重算候选长度，至少一件因 Zopfli 缩小。"
        if key in services:
            record["serviceAB"] = services[key]
        if shared:
            record["sharedOnly"] = shared
        if added:
            record["supplemental"] = added
        output.append(record)
    browser = {
        k: {"sha256": h, "suites": {key: x["suite"] for key, x in runs.items()}}
        for k, (h, runs) in batches.items()
    }
    summary = {k: Counter(row[k] for row in output) for k in ("scope", "web", "unit")}
    yield dict(
        record="independent",
        **stamp,
        mapSha256=MAP_SHA,
        probes=probes,
        browser=browser,
        python={k: r[2] for k, r in python.items()},
        summary=summary,
    )
    yield from output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frontend", type=Path, default=ROOT / "frontend")
    parser.add_argument("--services", action="store_true", help="Run six extra A/B service checks")
    parser.add_argument("--commit", default="")
    parser.add_argument(
        "--browser",
        type=Path,
        action="append",
        default=[],
        help="fe11_browser.py --observations export, one per engine",
    )
    parser.add_argument(
        "--probe",
        choices=(*ENGINES, "build", *EXTRA),
        action="append",
        default=[],
        help="Use groups for the lazy editor build, sync for the synchronous editor build",
    )
    for label in ("a", "b"):
        parser.add_argument("--source-" + label, type=Path, help="Python repository snapshot")
        parser.add_argument("--python-" + label, type=Path, help="Complete verbose unittest output")
    for row in review(parser.parse_args()):
        print(json.dumps(row, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
