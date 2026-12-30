"""Verify selected services and engineering runs on reviewed Web increments."""

import argparse
import json
from pathlib import Path

from batch import BE, INT, ROOT, git, read_pins, require
from channel_results import CASES, extra, transcript
from evidence import checked_group, context
from increment import validate
from native_results import cargo
from quality_results import check
from scripts.build.artifacts import manifest
from scripts.build.common import digest
from service_lab import CHANNELS, REFRESH_DIGEST, REFRESH_PROOF, suite_names
from service_results import attempt, routes, service_catalog, summarize

RECORDS = {
    "008": "4d13a821b7dcc6c424bc0b6371b2c542754edc27f5c89216ad0722fa40c9e03c",
    "009": "eb003986b7f8a397275c6345c72c595af798fc55585963be113f3cab2b628367",
    "011": "de318f98be9c67a8ff65b3a8d927c38ba3dbc5e791b61b979d579f105698821a",
    "012": "3860ebbd57e91e853bf366602b22afeb3f3c501b013dc9bcd79dbb8b5c09c261",
    "013": "cdb3c500ebbbe8f608f74c89a3156b0617314b00a07ea4475f5807dd04368039",
    "014": "2844917ce807a534208809fc47944fe5af923332a231b84f896552d6f910dbef",
    "015": "6c51831e20c149bd520c1ecbe5506e592d7aecd5b47148febac6fd1dcb2ea13e",
    "016": "0278c172c456209f3cc8d67c4c35a68171278b9b5ac2ba50b8d4f66ace4f1619",
}
SUITES = tuple(
    "terminal terminal_input terminal_observations terminal_poll terminal_slots terminal_transport live_scope roles target_requests chat_controls late order_seen terminal_browser workspace_presence".split()
)


def reviewed(number):
    require(number in RECORDS, "Unreviewed increment")
    book = ROOT / "docs/acceptance" / number
    pins = read_pins(ROOT / f"integration/batches/{number}.json")
    require(digest(book / "increment.json") == RECORDS[number], "Review changed increment")
    matrix = json.loads((book / "increment.json").read_bytes())
    require(
        {k: v["commit"] for k, v in matrix["branches"].items()} == pins
        and digest(book / "versions.json") == matrix["versions"]
        and matrix["kind"] == "incremental"
        and set(matrix["groups"]) == {"B", "D"},
        "Wrong sources",
    )
    validate(matrix["groups"], {v["run"] for v in matrix["groups"].values()})
    return pins, matrix


def engineering(logs, number):
    pins, matrix = reviewed(number)
    book = ROOT / "docs/acceptance" / number
    reports = {}
    observed = {}
    for g, log in zip("BD", logs, strict=True):
        reports[g], observed[g] = check(log, g, pins, book / f"engineering-{g}.json", matrix)
    require(
        observed["B"] == observed["D"] and reports["B"]["run"] != reports["D"]["run"],
        "Different frontend reports",
    )
    rust = cargo(logs[1], json.loads((book / "engineering-D.json").read_bytes()), pins[INT])
    return dict(batch=matrix["batch"], runs=reports, current=observed["B"], cargo=rust, kind="incremental")


def verify_names(names, mode):
    # The runner numbers completions, not launches. attempt() checks the sequence and total.
    require(len(names) == len(set(names)), "Duplicate service")
    if mode == "initial":
        require(set(names) == set(SUITES), "Wrong first service selection")
    else:
        require(mode == "repeat" and names and set(names) <= set(SUITES), "Unexpected test selection")


def read_attempt(folder, mode, pins, proof, ids):
    captures = folder / "captures"
    rows, facts = attempt(
        captures, folder / "result.log", proof["binarySha256"], ids, SUITES, service_catalog(pins)
    )
    verify_names(rows, mode)
    lab = folder / "lab"
    require(
        manifest(lab / "frontend/dist")["sha256"] == proof["frontendSha256"]
        and digest(lab / REFRESH_PROOF) == REFRESH_DIGEST,
        "Wrong service inputs",
    )
    scripts = (
        ["test_rust_" + n + ".py" for n in rows]
        + ["rust_regression.py"]
        + [path for path, _ in CHANNELS.values()]
    )
    for file in scripts:
        key = "scripts/" + file
        require((lab / key).read_bytes() == git(ROOT, "show", pins[BE] + ":" + key), "Changed driver")
    for name in rows.keys() & CASES.keys():
        rows[name]["channel"] = transcript(name, captures / (name + ".log"), rows[name])
    return mode, rows, facts


def check_retests(supplements):
    source = {
        "firefox-paste": "firefox",
        "webkit-repeat": "webkit",
        "webkit-close1": "webkit",
        "webkit-close2": "webkit",
    }
    for key, engine in source.items():
        if key in supplements:
            require(supplements[engine]["terminal_browser"]["exit"] != 0, "Unexpected supplemental run")
    require(
        ("webkit-close1" in supplements) == ("webkit-close2" in supplements),
        "Two independent traces required",
    )


def services(args):
    pins, matrix = reviewed(args.number)
    root = args.matrix.resolve(strict=True)
    source = context(root, pins)
    require(
        source[2] == {k: matrix[k] for k in ("snapshot", "batch", "versions")}
        and source[1] == matrix["sources"]
        and source[0]["branches"] == matrix["branches"]
        and set(SUITES) <= set(suite_names(pins)),
        "Different service matrix",
    )
    for g, proof in matrix["groups"].items():
        require(checked_group(root, source, g)[1] == proof, "Different increment")
    d = matrix["groups"]["D"]
    ids = routes(pins)
    attempts = [read_attempt(args.initial, "initial", pins, d, ids)]
    attempts.extend(read_attempt(folder, "repeat", pins, d, ids) for folder in args.repeat)
    results = summarize(ids, SUITES, attempts)
    results["http"] = {k: v for k, v in results["http"].items() if v}
    runs = {}
    for key, folder, engine in (
        ("firefox", args.firefox, "firefox"),
        ("webkit", args.webkit, "webkit"),
        ("firefox-paste", args.paste, "firefox"),
        ("webkit-repeat", args.webkit_repeat, "webkit"),
        ("webkit-close1", args.trace[0] if args.trace else None, "webkit"),
        ("webkit-close2", args.trace[1] if args.trace else None, "webkit"),
    ):
        if folder:
            require(folder.resolve() not in runs, "Duplicate browser input")
            runs[folder.resolve()] = (
                key,
                extra(
                    folder,
                    engine,
                    key == "firefox-paste",
                    pins,
                    d,
                    ids,
                    repeat=key == "webkit-repeat",
                    trace=key.startswith("webkit-close"),
                ),
            )
    supplements = dict(runs.values())
    check_retests(supplements)
    return dict(
        batch=matrix["batch"],
        kind="incremental",
        group="D",
        pins=pins,
        run=d["run"],
        binary=d["binarySha256"],
        web=d["frontendSha256"],
        reference="python-source",
        referenceBuild=matrix["groups"]["B"]["run"],
        extra=supplements,
        **results,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--number", required=True, choices=tuple(RECORDS))
    sub = parser.add_subparsers(dest="command", required=True)
    e = sub.add_parser("engineering")
    e.add_argument("output", type=Path)
    e.add_argument("logs", type=Path, nargs=2)
    s = sub.add_parser("services")
    for n in ("matrix", "output", "initial", "firefox", "webkit"):
        s.add_argument(n, type=Path)
    s.add_argument("--repeat", type=Path, action="append", default=[])
    s.add_argument("--paste", type=Path)
    s.add_argument("--webkit-repeat", type=Path)
    s.add_argument("--trace", type=Path, nargs=2)
    args = parser.parse_args()
    data = engineering(args.logs, args.number) if args.command == "engineering" else services(args)
    with args.output.open("x") as dest:
        print(json.dumps(data, indent=2, sort_keys=True), file=dest)
    print(data["batch"], args.command, data.get("initialFailures"), data.get("remainingFailures"))


if __name__ == "__main__":
    main()
