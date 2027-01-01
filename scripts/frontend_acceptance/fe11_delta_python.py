"""FE11.10 synthetic Python checks, with and without successful-call observation.

This program never changes a test or its assertions. The monitored child uses
CPython 3.12+ PY_RETURN for synchronous TestCase assertions. It records only the
caller's file alias, test method and source line, never values. In-process ASGI
fixtures only. Both children reject network access. The standard library may discover local shared libraries.
"""

import argparse
import ast
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re
import runpy
import socket
import subprocess
import sys
import tempfile
import unittest

# alias, methods, distinct calls, native unittest module
GROUPS = {
    "api": (1, 2, "test_task_progress"),
    "capacity": (1, 21, "__main__"),
    "db": (9, 53, "test_plan_history"),
    "rpc": (8, 36, "test_plan_proposals"),
}
REPEATED = {
    "api:119": 2,  # stale and current
    **{"db:" + str(n): 7 for n in (106, 108, 109, 110, 111)},  # all invalid replacements
    **{"capacity:" + str(n): 4 for n in (29, 30, 31, 36)},  # full table, same table, overflow
    **{"capacity:" + str(n): 3 for n in (38, 40, 41, 42, 43)},
}
ASSERTIONS = {
    "assertEqual",
    "assertFalse",
    "assertGreater",
    "assertIn",
    "assertIsNone",
    "assertIsNotNone",
    "assertNotEqual",
    "assertNotIn",
    "assertTrue",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def fingerprint(path):
    return sha256(path.read_bytes()).hexdigest()


def monitor(path, sites, observed):
    """Observe successful synchronous returns. Never replace unittest methods."""
    mon = sys.monitoring
    tool = mon.PROFILER_ID
    mon.use_tool_id(tool, "FE11 synthetic assertion observation")

    def returned(code, offset, value):
        caller = sys._getframe(2)
        if caller.f_code.co_filename != path:
            return
        line = str(caller.f_lineno)
        if line not in sites:
            return
        expected = sites[line]
        require(
            expected["method"].endswith("." + caller.f_code.co_qualname)
            and expected["assertion"] == code.co_name,
            "Changed caller at " + line,
        )
        observed[line] += 1

    mon.register_callback(tool, mon.events.PY_RETURN, returned)
    for name in ASSERTIONS:
        mon.set_local_events(tool, getattr(unittest.TestCase, name).__code__, mon.events.PY_RETURN)

    def release():
        for name in ASSERTIONS:
            mon.set_local_events(tool, getattr(unittest.TestCase, name).__code__, 0)
        mon.register_callback(tool, mon.events.PY_RETURN, None)
        mon.free_tool_id(tool)

    return release


def worker(config):
    blocked = []

    def audit(event, args):
        if event == "subprocess.Popen":
            # ctypes.util.find_library can invoke ldconfig during asyncssh import.
            frame = sys._getframe(1)
            while frame:
                if frame.f_globals.get("__name__") == "ctypes.util":
                    return
                frame = frame.f_back
        if (
            event
            in {
                "socket.connect",
                "socket.bind",
                "socket.sendto",
                "socket.sendmsg",
                "subprocess.Popen",
                "os.exec",
                "os.system",
            }
            or event.startswith("socket.get")
            or (event == "socket.__new__" and args[1] in (socket.AF_INET, socket.AF_INET6))
        ):
            blocked.append(event)
            raise RuntimeError("Synthetic tests only")

    sys.addaudithook(audit)
    root = Path(config["candidate"])
    sys.path[:0] = [str(root / "backend"), str(root / "tests")]
    file = config["file"]
    group = config["group"]
    label = GROUPS[group][2]
    expected = (
        Path(config["services"]) / "scripts/frontend_acceptance/fe11_capacity_service.py"
        if group == "capacity"
        else root / "tests" / (label + ".py")
    )
    require(file == str(expected) and fingerprint(expected) == config["sha256"], "Incorrect synthetic test")
    require(all(method.startswith(label + ".") for method in config["methods"]), "Wrong module")
    hits = Counter()
    stop = monitor(file, config["sites"], hits) if config["observe"] else None
    try:
        if config["group"] == "capacity":
            sys.argv = [file]
            runpy.run_path(file, run_name="__main__")
        else:
            sys.argv = ["unittest", "-v", *config["methods"]]
            runpy.run_module("unittest", run_name="__main__", alter_sys=True)
    except SystemExit as error:
        if error.code:
            raise
    finally:
        if stop:
            stop()
    require(not blocked, "Unexpected network or process request")
    if config["observe"]:
        print(json.dumps(hits, sort_keys=True))


def calls(path, numbers, module):
    source = ast.parse(path.read_bytes())
    sites = {}
    for cls in (n for n in source.body if isinstance(n, ast.ClassDef)):
        for method in (
            n
            for n in cls.body
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test_")
        ):
            for node in ast.walk(method):
                if not isinstance(node, ast.Call) or node.lineno not in numbers:
                    continue
                member = node.func
                if not (
                    isinstance(member, ast.Attribute)
                    and member.attr in ASSERTIONS
                    and isinstance(member.value, ast.Name)
                    and member.value.id == "self"
                ):
                    continue
                key = str(node.lineno)
                require(key not in sites, "Repeated assertion at " + key)
                sites[key] = {"method": ".".join([module, cls.name, method.name]), "assertion": member.attr}
    require(set(map(int, sites)) == numbers, "Not a result assertion in a test method")
    return sites


def specs(root, services):
    from fe11_delta_review import FILES, INDEX, named, requirements
    from fe11_delta_run import HERE, COMMIT

    files = named(HERE / "fe11_delta_files.tsv", "alias", FILES)
    items = named(HERE / "fe11_delta_index.tsv", "id", INDEX)
    require(
        {a for a, m in files.items() if m["group"] in ("asgi", "python")} == set(GROUPS),
        "Unknown Python source",
    )
    needs = defaultdict(set)
    by_id = {}
    for ident, row in items.items():
        refs = []
        for alias, num in requirements(row["checks"]):
            if alias in GROUPS:
                needs[alias].add(num)
                refs.append(alias + ":" + str(num))
        if refs:
            by_id[ident] = refs
    config = {}
    for key, (amount, distinct, module) in GROUPS.items():
        item = files[key]
        source = services if item["overlay"] else root
        path = (source / item["path"]).resolve()
        require(source != root if key == "capacity" else source == root, "Incorrect overlay")
        require(path.is_relative_to(source) and fingerprint(path) == item["sha256"], "Changed fixture " + key)
        sites = calls(path, needs[key], module)
        methods = sorted({ref["method"] for ref in sites.values()})
        require(len(methods) == amount and len(sites) == distinct, "Unexpected method selection " + key)
        config[key] = dict(path=item["path"], sha256=item["sha256"], sites=sites, methods=methods)
    return dict(commit=COMMIT, index=INDEX, files=FILES, checks=config, items=by_id)


def check_log(raw, methods):
    pending = False
    found = []
    summary = False
    complete = False
    for line in raw.splitlines():
        require(not complete, "Unexpected text after completion")
        if line.startswith("test_"):
            require(not pending and not summary, "Missing method outcome")
            match = re.fullmatch(r"(test_\w+) \(([\w.]+)\) \.\.\. (.*)", line)
            require(match and match[2].endswith("." + match[1]), "Unexpected method")
            found.append(match[2])
            pending = True
            line = match[3]
        if line.startswith("Executing <Task ") or not line or line.startswith("---"):
            continue
        if line == "ok" and pending:
            pending = False
        elif not pending and not summary and re.fullmatch(rf"Ran {len(methods)} tests? in [0-9.]+s", line):
            summary = True
        else:
            require(summary and line == "OK", "Unsuccessful or incomplete test")
            complete = True
    require(complete and sorted(found) == methods, "Missing, duplicate or unexpected method")


def check_counts(group, sites, hits):
    expected = {line: REPEATED.get(group + ":" + line, 1) for line in sites}
    require(
        all(type(x) is int for x in hits.values()) and hits == expected,
        "Unexpected assertion counts " + group,
    )


def launch(root, services, folder, group, config, observe):
    path = (services if group == "capacity" else root) / config["path"]
    payload = dict(
        candidate=str(root),
        services=str(services),
        sha256=config["sha256"],
        file=str(path),
        group=group,
        sites=config["sites"],
        methods=config["methods"],
        observe=observe,
    )
    with tempfile.TemporaryDirectory(dir=folder) as home:
        outcome = subprocess.run(
            [sys.executable, "-I", "-B", str(Path(__file__).resolve()), "--worker"],
            env={"HOME": home, "TMPDIR": home, "LANG": "C.UTF-8"},
            cwd=home,
            input=json.dumps(payload),
            text=True,
            capture_output=True,
            timeout=120,
        )
    log = folder / (group + (".observed.log" if observe else ".plain.log"))
    clean = (
        outcome.stderr.replace(home, "<private>")
        .replace(str(root), "<candidate>")
        .replace(str(services), "<services>")
        .replace(str(Path.home()), "<home>")
    )
    log.write_text(clean)
    require(outcome.returncode == 0, "Failed method batch " + log.name)
    check_log(clean, config["methods"])
    if observe:
        hits = json.loads(outcome.stdout)
        check_counts(group, config["sites"], hits)
        (folder / (group + ".hits.json")).write_text(json.dumps(hits, sort_keys=True) + "\n")
    else:
        require(not outcome.stdout, "Unexpected plain output")


def confirm(root, services, lab, run, trial):
    require(hasattr(sys, "monitoring"), "Use CPython 3.12 or newer")
    data = specs(root, services)
    frozen = bool(re.fullmatch(r"[0-9a-f]{40}", data["commit"]))
    require(trial != frozen, "A preview must be explicitly labelled --trial")
    if frozen:
        from fe11_non_tap import archive

        for name in ("backend", "tests"):
            expected = archive(data["commit"], name)
            actual = {
                p.relative_to(root).as_posix(): p.read_bytes()
                for p in (root / name).rglob("*")
                if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"
            }
            require(expected == actual, "Unpinned " + name)
    data.update(trial=trial, collector=fingerprint(Path(__file__)), logs={}, observed={}, required=REPEATED)
    if run:
        lab.mkdir(parents=True, mode=0o700, exist_ok=False)
        for observe in (False, True):
            for key, group in data["checks"].items():
                launch(root, services, lab, key, group, observe)
    for key, group in data["checks"].items():
        for mode in ("plain", "observed"):
            log = lab / (key + "." + mode + ".log")
            check_log(log.read_text(), group["methods"])
            data["logs"][log.name] = fingerprint(log)
        file = lab / (key + ".hits.json")
        counts = json.loads(file.read_text())
        check_counts(key, group["sites"], counts)
        data["logs"][file.name] = fingerprint(file)
        data["observed"].update({key + ":" + line: n for line, n in counts.items()})
    report = lab / "results.json"
    if run:
        require(specs(root, services)["checks"] == data["checks"], "Fixtures changed during run")
        report.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
    else:
        require(json.loads(report.read_text()) == data, "Different run, sources, logs or counts")
    return data


def main():
    if sys.argv[1:] == ["--worker"]:
        return worker(json.load(sys.stdin))
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--candidate", required=True, type=Path)
    cli.add_argument("--services", required=True, type=Path)
    cli.add_argument("--trial", action="store_true")
    action = cli.add_mutually_exclusive_group(required=True)
    action.add_argument("--out", type=Path)
    action.add_argument("--review", type=Path)
    args = cli.parse_args()
    result = confirm(
        args.candidate.resolve(),
        args.services.resolve(),
        (args.out or args.review).resolve(),
        bool(args.out),
        args.trial,
    )
    print(
        json.dumps(
            dict(
                commit=result["commit"],
                trial=args.trial,
                distinct=len(result["observed"]),
                calls=sum(result["observed"].values()),
            )
        )
    )


if __name__ == "__main__":
    main()
