"""Review W18-567 using the original replay tree, not the newer expansion test.

Run with frozen .7 replay helpers and an unmodified .7 historical archive.
The old replay records the backend kind only. Externally document which
Rust binary was launched for the supplied directory. Do not pool runs.
"""

import argparse
from collections import Counter
import json
from pathlib import Path

from fe11_delta_review import FILES, INDEX, named
from fe11_delta_run import COMMIT, EIGHT, SEVEN, ENGINES, HERE, build, move_root, stamp
from fe11_replay_review import GROUPS, inspect_run, load_results, oracles, references
from fe11_snapshot import ARCHIVES, LIVE, archive_digest, inventory_digest
from matrix import ROOT, require
from pair_evidence import read_reports, resources

CASE = "interaction_focus_pair-case-move"
KEY = "W18-567"
REFERENCE = "scripts/frontend_acceptance/interaction_focus_pair.mjs:122"


def observed(checks, narrow):
    device, w, h = ("touch", 390, 844) if narrow else ("mouse", 1360, 840)
    require(
        [c["id"] for c in checks] == [KEY, "FE3.account.scope"]
        and checks[0]["check"] == REFERENCE
        and checks[1]["check"] == "scripts/frontend_acceptance/registry_fixture.mjs:75",
        "The source or scope of the focus observation changed",
    )
    for check in checks:
        require(
            check["column"] == "checks"
            and check["input"] == device
            and check["viewport"] == dict(width=w, height=h),
            "Wrong device or viewport",
        )


def verify_sources(root, candidate):
    files = named(HERE / "fe11_delta_files.tsv", "alias", FILES)
    row = named(HERE / "fe11_delta_index.tsv", "id", INDEX)[KEY]
    require(
        row["serviceChecks"] == CASE + "=" + KEY and "move:71,74,87,122,138" in row["checks"].split(),
        "Recheck focus sources",
    )
    move = files["move"]
    require(
        not move["overlay"] and move["path"] + ":122" == REFERENCE,
        "An overlay cannot replace the original focus trial",
    )
    require(
        stamp(root / move["path"]) == stamp(move_root(candidate) / move["path"]) == move["sha256"],
        "Different focus test",
    )
    require(
        archive_digest(ROOT / "docs") == ARCHIVES
        and inventory_digest(ROOT / "docs/product-inventory") == LIVE,
        "Different archive or inventory",
    )
    return move["sha256"]


def expected(history, backend, focus_only):
    selected = [
        (c, e)
        for c, e in history
        if c.backend == backend and (not focus_only or c.entry == "interaction_focus_pair")
    ]
    names = {c.name + "-" + engine for c, engine in selected}
    require(len(names) == len(selected), "Duplicate replay scenario")
    if focus_only:
        exact = {
            f"interaction_focus_pair-case-{case}{mobile}-{backend}-{engine}"
            for case in ("empty", "expand", "move")
            for mobile in ("", "-narrow")
            for engine in ENGINES
        }
        require(names == exact, "Expected all 18 original focus scenarios")
    return names


def review(group, folder, candidate, partial, focus_only=False):
    require(folder.parent.name == ".local", "Use the original private replay directory")
    root = folder.parent.parent
    source = verify_sources(root, candidate)
    assets = resources(root / "frontend/dist")
    require(assets == resources(candidate / "frontend/dist"), "Different frontend assets")
    history = references()
    backend = GROUPS[group]
    names = expected(history, backend, focus_only)
    statuses = load_results(folder, names, partial)
    others = {}
    if focus_only:
        for (case, engine), versions in history.items():
            name = case.name + "-" + engine
            if name in names and not name.startswith(CASE + "-"):
                others[name] = inspect_run(
                    name, case, engine, oracles(versions), (root, folder, assets, statuses), False
                )
        require(len(others) == 12, "Missing original empty or expansion cases")
    trials = {}
    versions = {}
    for narrow in (False, True):
        scenario = CASE + ("-narrow-" if narrow else "-") + backend
        for engine in ENGINES:
            matches = [(c, h) for (c, e), h in history.items() if c.name == scenario and e == engine]
            require(len(matches) == 1, "Changed replay case")
            ((case, old),) = matches
            groups = oracles(old)
            name = scenario + "-" + engine
            original = inspect_run(name, case, engine, groups, (root, folder, assets, statuses), True)
            if original["status"] == "pass":
                require(
                    original["w"] == [KEY] and "negativeSuffix" not in original,
                    "Missing positive observation",
                )
                observed(original.pop("observations"), narrow)
                browser = original["browserVersion"]
                require(versions.setdefault(engine, browser) == browser, "Mixed browser versions")
                original.update(reference=REFERENCE, raw=stamp(folder / (name + ".jsonl")))
            if original["status"] == "failed" and original.get("failure") == "assertion":
                raw = folder / (name + ".jsonl")
                last = read_reports(raw)[-1]
                original.update(failedAtMarker=last.get("failed") == KEY, raw=stamp(raw))
            trials[name] = dict(archives=groups[0][0], **original)
    return dict(
        commit=COMMIT,
        index=INDEX,
        group=group,
        backend=backend,
        binaryHashRecorded=False,
        partial=partial,
        snapshot=assets,
        source=source,
        limitedTo="interaction_focus_pair" if focus_only else None,
        otherTrials=others,
        selected=len(names),
        complete=len(statuses),
        counts=dict(Counter(t["status"] for t in trials.values())),
        trials=trials,
    )


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("group", choices=("B", "D"))
    cli.add_argument("folder", type=Path)
    cli.add_argument("--candidate", required=True, type=Path)
    cli.add_argument("--partial", action="store_true", help="Progress only while the archived replay runs")
    cli.add_argument(
        "--focus-only",
        action="store_true",
        help="Exactly --entries interaction_focus_pair (18 cases per backend), never a full replay",
    )
    args = cli.parse_args()
    candidate = args.candidate.resolve(strict=True)
    build(candidate)
    report = review(args.group, args.folder.resolve(strict=True), candidate, args.partial, args.focus_only)
    if COMMIT == EIGHT:
        report["movementSource"] = SEVEN
    print(json.dumps(report, separators=(",", ":")))


if __name__ == "__main__":
    main()
