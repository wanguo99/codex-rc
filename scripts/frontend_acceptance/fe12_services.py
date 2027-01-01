"""Reconcile FE12 service runs. A complete observation can include a product gap."""

import argparse
from collections import Counter
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path

from fe11_replay_review import observations
from fe11_services import Probe, probes
from fe11_snapshot import CURRENT, encoded
from matrix import ROOT, require
from pair_evidence import ENGINES, read_reports, resources, summarize

FRONTEND = "2a6e7260c2673fae8a4a9e525d32cc7ae3e1a659"
RUST = "0db8c514c57544a2054f4d16cff406cbc604c5be"
HARNESS = "73d6111a67f21122882c804a68e9cddfd4e3bf5d"
BUILDS = {
    "AC": "d69bf4ab4847112776fe89bbef42e2e9cdf04b597ce737ebdea512d8f0c54ac2",
    "BD": "287a39b13cf325a9ed674729b8fc8daadd496a880d141e7bce461e68ec2a409f",
}
CASES = {
    "clients",
    "interaction-topics",
    "preferences-appearance",
    "uploads",
    "catalog-recovery",
    "task_views-parent",
}
POSITIVE = "appearance-current"


def inspect(group, folders, settings, layouts, recovery, binary):
    rust = group in "CD"
    require(rust == bool(binary) and len(folders) == 3, "Expected core, sync and supplement runs")
    roots = {path.resolve().parents[1] for path in folders}
    require(len(roots) == 1, "Different fixture roots")
    root = roots.pop()
    assets = resources(root / "frontend/dist")
    main = group in "AC"
    require(assets["manifestSha256"] == BUILDS["AC" if main else "BD"], "Different frozen frontend")
    header = dict(
        group=group,
        frontend=CURRENT if main else FRONTEND,
        backend=RUST if rust else CURRENT,
        harness=HARNESS,
        **assets,
    )
    if binary:
        header["rustSha256"] = sha256(binary.read_bytes()).hexdigest()
    cases = {
        p.name: p
        for extra in (False, True)
        for p in probes(group, extra)
        if p.name.rsplit("-", 1)[0] in CASES
    }
    require(len(cases) == 12, "Unexpected probe list")
    seen = {}

    def record(folder, path, probe, engine, verdict=None):
        key = probe.name, engine
        require(engine in ENGINES and key not in seen, "Repeated job")
        raw = read_reports(path)
        row = dict(group=group, case=probe.name, engine=engine, sha256=sha256(path.read_bytes()).hexdigest())
        if verdict and verdict["status"] == "failed":
            require(not verdict.get("checks"), "Partial result on failure")
            last = raw[-1] if raw else {}
            kind = last.get("kind")
            row.update(
                status="failed",
                kind=kind if kind in {"timeout", "assertion", "exception"} else "fixture",
                line=last.get("line") if isinstance(last.get("line"), int) else None,
            )
        else:
            version = raw[0]["browserVersion"]
            reports = summarize(probe, engine, raw, assets, version)
            checks = list(observations(folder, reports))
            require(checks, "No assertions")
            if verdict:
                require(
                    verdict["status"] == "observed"
                    and verdict["checks"] == checks
                    and verdict["version"] == version,
                    "Different source or evidence",
                )
            elif probe.suite == "layout":
                ids = {c["id"] for c in checks}
                require(
                    len(checks) == 10
                    and "FE12.H016.order.saved" in ids
                    and all(
                        "FE12.W19-517." + state in ids
                        for state in ("current", "previous", "both", "discussion")
                    ),
                    "Incomplete plan layout",
                )
            else:
                require(
                    len(reports[0]["checks"]) == 10 and len(reports[0]["serviceChecks"]) == 7,
                    "Incomplete positive settings test",
                )
            row.update(status="observed", version=version, checks=[c["id"] for c in checks])
        seen[key] = row

    for folder in folders:
        snapshot = json.loads((folder / "snapshot.json").read_bytes())
        require(
            snapshot["group"] == group
            and all(snapshot[k] == v for k, v in assets.items())
            and snapshot.get("rustSha256") == header.get("rustSha256"),
            "Unmatched artifact",
        )
        results = read_reports(folder / "results.jsonl")
        require(snapshot["selected"] == len(results), "Incomplete run")
        for result in results:
            name, engine = result["name"], result["engine"]
            probe = cases[name]
            require(engine in ENGINES and result["args"] == list(probe.args), "Different job")
            record(root, folder / f"{name}-{engine}.jsonl", probe, engine, result)
    require(len(seen) == 36, "Missing desktop or touch run")
    for engine in ENGINES:
        for size in ("desktop", "narrow"):
            probe = Probe("rust" if rust else "python", POSITIVE, "", size == "narrow")
            record(ROOT, settings / (("rust-" if rust else "") + f"{engine}-{size}.jsonl"), probe, engine)
            layout = Probe(probe.backend, "layout", "", size == "narrow")
            record(root, layouts / f"{engine}-{size}.jsonl", layout, engine)
    snapshot = json.loads((recovery / "snapshot.json").read_bytes())
    require(
        snapshot["group"] == group
        and snapshot["selected"] == 6
        and all(snapshot[k] == v for k, v in assets.items())
        and snapshot.get("rustSha256") == header.get("rustSha256"),
        "Different recovery artifact",
    )
    for result in read_reports(recovery / "results.jsonl"):
        name, engine = result["name"], result["engine"]
        require(
            name in {"catalog-recovery-default", "catalog-recovery-narrow"} and engine in ENGINES,
            "Unexpected recheck",
        )
        probe = Probe(cases[name].backend, "catalog", "recovery", cases[name].narrow)
        require(result["args"] == list(probe.args), "Different recovery input")
        replay = replace(probe, suite="recheck")
        record(recovery.resolve().parents[1], recovery / f"{name}-{engine}.jsonl", replay, engine, result)
    require(len(seen) == 54, "Incomplete group")
    header["counts"] = dict(Counter(r["status"] for r in seen.values()))
    return [header, *(seen[k] for k in sorted(seen))]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("group", choices=list("ABCD"))
    parser.add_argument("folders", nargs=3, type=Path)
    parser.add_argument("--settings", required=True, type=Path)
    parser.add_argument("--layouts", required=True, type=Path)
    parser.add_argument("--recovery", required=True, type=Path)
    parser.add_argument("--rust-binary", type=Path)
    args = parser.parse_args()
    rows = inspect(args.group, args.folders, args.settings, args.layouts, args.recovery, args.rust_binary)
    for row in rows:
        print(encoded(row).decode(), end="")
    return int(bool(rows[0]["counts"].get("failed")))


if __name__ == "__main__":
    raise SystemExit(main())
