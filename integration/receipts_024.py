"""Replay H029 overlap, H053/H054 damage and stopped archive copies on a frozen pair."""

import argparse
import json
from tempfile import TemporaryDirectory
from pathlib import Path
import re
import shutil

from batch import BE, FE, ROOT, read_pins, require
import batch_integrity as old
import batch_restart_023 as restart
from candidate_controls import bound
import decision_services as driver
import integrity_022 as live
from evidence import checked_group, context
from prepare_matrix import extract
from scripts.build.common import digest, read
from timing_review import change

CASES = {"H029": "INT-071", live.ACTIVE: "INT-089/090", restart.CASE: "INT-089"}


def prepare(folder, group, pins):
    extract(ROOT, pins["main"], folder, ("backend", "tests", "docs/product-inventory"))
    extract(ROOT, pins[BE], folder, ("scripts",))
    extract(ROOT, pins[FE], folder / "fe", ("scripts",))
    for name in (*old.HELPERS, old.PROBE, live.ACTIVE + ".py"):
        shutil.copyfile(Path(__file__).with_name(name), folder / name)
    for name, expected in old.HELPERS.items():
        require(digest(folder / name) == expected, "Review service helper")
    source = folder / "scripts/test_rust_p3_writes.py"
    anchor = "    if rust:\n        await damaged_batches(t, peer, body, url, result)"
    (folder / "integrity_022_cases.py").write_text(
        change(source.read_text(), anchor, "    await observe(t, peer, body, url, result)\n" + anchor)
    )
    # Keep the same per-group service for the seed and each restored copy.
    text = Path(restart.__file__).with_name(restart.CASE + ".py").read_text()
    text = change(text, "peer, True)", 'peer, sys.argv[1] in "CD")')
    text = change(text, 'Path("/rc/D")', '(Path("/rc") / sys.argv[1])')
    (folder / (restart.CASE + ".py")).write_text(text.replace('"D"', repr(group)))
    adapter = Path(__file__).with_name("reconcile_state.py").read_text()
    (folder / "reconcile_state.py").write_text(
        change(adapter, '["/rc/A", "-c", config]', f'["/rc/{group}", "-c", config]')
    )
    diagnostic = folder / "scripts/test_rust_fleet_diagnostics.py"
    require(
        "            counts(view, a, HIDDEN)\n        a.host.unknown = False" in diagnostic.read_text(),
        "Review delayed snapshot assertion",
    )
    probe = Path(__file__).with_name("target_019_service_probe.py").read_text()
    if group in "CD":
        probe = change(probe, '(["A"], ["B"])', '(["C"], ["D"])')
        probe = change(
            probe, "diagnostic.overlap(home, None,", 'diagnostic.overlap(home, Path("/rc") / sys.argv[1],'
        )
    (folder / "H029.py").write_text(probe)
    return {file.name: digest(file) for file in (*folder.glob("*.py"), source, diagnostic)}


def restart_rows(raw, group):
    lines = raw.decode("ascii").splitlines()
    if group in "AB":
        require(
            len(lines) == 6
            and lines[0] == "Codex RC configuration is valid."
            and re.fullmatch("HTTPS certificate SHA-256: [a-f0-9]{64}", lines[1]),
            "Unexpected Python startup",
        )
        lines = lines[2:]
    require(
        len(lines) == 4
        and re.fullmatch(
            "PASS: [1-9][0-9]* v2 HTTP operations validated against the reference route models", lines[-1]
        ),
        "Missing route validation",
    )
    require(all(line.startswith("RC023 ") for line in lines[:-1]), "Missing restart observations")
    return [json.loads(line[6:]) for line in lines[:-1]]


def observations(raw, group, case):
    if case == live.ACTIVE:
        return live.observations(raw, group, case)
    if case == restart.CASE:
        return restart_rows(raw, group)
    require(case == "H029", "Unknown case")
    lines = raw.decode().splitlines()
    require(lines.count("INT packaged") == (3 if group in "AB" else 0), "Missing packaged runs")
    routes = [
        m[1]
        for s in lines
        if (
            m := re.fullmatch(
                r"PASS: ([1-9]\d*) v2 HTTP operations validated against the reference route models", s
            )
        )
    ]
    require(len(routes) == 1, "Missing route checks")
    return dict(routes=int(routes[0]), modes=[s[9:] for s in lines if s.startswith("INT H029 ")])


def conforms(case, group, row):
    if case == live.ACTIVE:
        return live.conforms(case, group, row)
    if case == restart.CASE:
        expected = [
            [name, name, name, True, 404 if i == 1 else 200, i != 1, None if i == 1 else name, 1, 2, 1, 0, 0]
            for i, name in enumerate(restart.ROWS)
        ]
        return json.dumps(row) == json.dumps(expected)
    return case == "H029" and row["modes"] == ["account", "anonymous", "api_key"]


def verify(args, pins, batch):
    matrix = args.matrix.resolve(strict=True)
    frame = context(matrix, pins)
    original = args.dest / "result.json"
    data = read(original)
    require(data["batch"] == batch and data["pins"] == pins, "Different matrix")
    require(
        [(r["group"], r["case"]) for r in data["rows"]] == [(g, c) for g in args.groups for c in CASES],
        "Missing case",
    )
    for group in args.groups:
        _, proof = checked_group(matrix, frame, group)
        with TemporaryDirectory() as tmp:
            files = prepare(Path(tmp) / "src", group, pins)
        for r in data["rows"]:
            if r["group"] != group:
                continue
            case = r["case"]
            root = args.dest / (group + "-" + case)
            raw = root / (group + ".out")
            require(
                r["run"] == proof["run"]
                and r["binary"] == proof["binarySha256"]
                and r["web"] == proof["frontendSha256"]
                and files == r["fixtures"],
                "Changed candidate or fixtures",
            )
            require(
                r["exit"] == 0
                and digest(raw) == r["stdout"]
                and digest(root / (group + ".err")) == r["stderr"],
                "Changed or unsuccessful run",
            )
            obs = observations(raw.read_bytes(), group, case)
            require(conforms(case, group, obs), "Decision mismatch")
            r.update(verified=obs)
    data.update(original=digest(original), decoder=digest(Path(__file__)))
    with (args.dest / "verified.json").open("x") as out:
        print(json.dumps(data, sort_keys=True, indent=2), file=out)
    print("Verified", len(data["rows"]), batch)
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pins", type=Path)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("dest", type=Path)
    parser.add_argument("groups", choices=["AB", "CD"])
    parser.add_argument("--read", action="store_true")
    args = parser.parse_args()
    pins = read_pins(args.pins)
    batch = read(args.matrix / "versions.json")["batch"]
    if args.read:
        return verify(args, pins, batch)
    run = bound(
        driver.run,
        PINS={batch: (digest(args.pins), batch, args.groups)},
        fixed=lambda _: pins,
        CASES=CASES,
        prepare=prepare,
        observations=observations,
        conforms=conforms,
        __file__=__file__,
    )
    return run(batch, args.matrix.resolve(strict=True), args.dest.absolute())


if __name__ == "__main__":
    raise SystemExit(main())
