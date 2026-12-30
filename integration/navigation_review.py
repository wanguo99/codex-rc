"""Rebuild 012 and 013 first-message and gesture evidence independently from private logs."""

import argparse
from itertools import product
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from batch import FE, ROOT, git, require
import blank_012 as blank
from candidate_controls import bound
import explain
from frontend_increment import reviewed
import navigation_013 as newer
import navigation_recovery as recovery
from paired import ENGINES
from rollup import tls_files
from scripts.build.common import digest

VIEWS = ("desktop", "touch")


def source_inputs(number, matrix):
    require(number in ("012", "013"), "Select a reviewed navigation version")
    pins, book = reviewed(number)
    drivers = blank if number == "012" else newer
    get = recovery.projection if number == "012" else bound(recovery.projection, reviewed=newer.inputs)
    expected = {}
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        path = root / blank.PREFIX / "fe13_blank_pair.py"
        path.parent.mkdir(parents=True)
        path.write_bytes(git(ROOT, "show", pins[FE] + ":" + blank.PREFIX + path.name))
        require(digest(path) == drivers.DRIVERS[path.name], "Wrong Python fixture")
        for group in "BD":
            target, proof, p, b, _ = get(matrix, group)
            require((p, b) == (pins, book), "Wrong build pairing")
            if group == "D":
                bound(explain.blank_target, BLANK_SHA=drivers.DRIVERS[path.name])(root)
            expected[group] = (proof, tls_files(target / "frontend/dist"), digest(path))
    return drivers, book, expected


def http(directory, drivers, book):
    config = recovery if drivers is blank else newer
    expected = []
    files = ["frontend/tests/" + k for k in config.FIXTURES]
    for runtime in ("node", *ENGINES):
        log = directory / ("recovery-" + runtime + ".log")
        require(log.resolve() == log, "Unexpected path")
        counts = recovery.counts(log.read_text(), 0, runtime)
        if runtime == "node":
            require(counts["tests"] == (41 if drivers is blank else 50), "Wrong transport test population")
        expected.append(
            dict(
                runtime=runtime,
                tests=files[:-1] if runtime == "node" else files[-1:],
                counts=counts,
                exit=0,
                sha256=digest(log),
            )
        )
    b = book["groups"]["B"]
    result = dict(
        commit=book["branches"][FE]["commit"],
        batch=book["batch"],
        run=b["run"],
        web=b["frontendSha256"],
        scope="frontend-fixtures",
        tool=digest(Path(config.__file__)),
        fixtures=config.FIXTURES,
        runs=expected,
    )
    require(result == json.loads((directory / "report.json").read_bytes()), "Changed HTTP or gesture report")
    return result


def read_report(raw):
    matches = []
    for line in raw.splitlines():
        if not line.startswith(b"{"):
            continue
        try:
            data = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict) and "checks" in data:
            matches.append(data)
    require(len(matches) <= 1, "Ambiguous browser record")
    return matches[0] if matches else {}


def attempts(paths, active, drivers, book, builds):
    result = {}
    for directory in paths:
        require(directory == directory.resolve() and not directory.is_relative_to(ROOT), "Private directory")
        for data in (directory / "observations.jsonl").read_bytes().splitlines():
            row = json.loads(data)
            key = tuple(row[k] for k in ("group", "case", "engine", "view"))
            require(key in active and key not in result and type(row["exit"]) is int, "Unexpected case")
            group, case, engine, view = key
            proof, web, driver = builds[group]
            log = directory / ("-".join(key[1:]) + ".log")
            require(log == log.resolve(), "Symlink")
            raw = log.read_bytes()
            item = drivers.observations(raw, row["exit"], *key, proof["frontendFiles"])
            item.update(
                batch=book["batch"],
                run=proof["run"],
                group=group,
                case=case,
                engine=engine,
                view=view,
                log=digest(log),
                driver=driver,
            )
            require(row == item, "Changed observation")
            detail = read_report(raw)
            require(not detail or all(detail.get(k) == v for k, v in web.items()), "Different HTTPS assets")
            if not item["passed"]:
                kind = detail.get("kind")
                item["reason"] = kind if kind in ("timeout", "assertion", "exception") else "incomplete"
                if type(detail.get("line")) is int:
                    item["line"] = detail["line"]
            result[key] = item
    require(set(result) == active and result, "Incomplete attempt set")
    return result


def main(args):
    drivers, book, builds = source_inputs(args.number, args.matrix.resolve(strict=True))
    active = set(product("B", drivers.CASES, ENGINES, VIEWS)) | set(
        product("D", drivers.CASES[:2], ENGINES, VIEWS)
    )
    first = attempts(args.initial, active, drivers, book, builds)
    bad = {k for k, v in first.items() if not v["passed"]}
    again = attempts(args.retry, bad, drivers, book, builds) if args.retry or bad else {}
    report = dict(
        batch=book["batch"],
        http=http(args.http, drivers, book),
        first=list(first.values()),
        retest=list(again.values()),
        tools={Path(m.__file__).name: digest(Path(m.__file__)) for m in (blank, recovery, drivers)},
    )
    with args.output.open("x") as f:
        print(json.dumps(report, indent=2, sort_keys=True), file=f)
    print(len(first), len(bad), len(again), sum(not r["passed"] for r in again.values()))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("number", choices=("012", "013"))
    for k in ("matrix", "http", "output"):
        cli.add_argument(k, type=Path)
    cli.add_argument("--initial", nargs="+", type=Path, required=True)
    cli.add_argument("--retry", nargs="+", type=Path, default=[])
    main(cli.parse_args())
