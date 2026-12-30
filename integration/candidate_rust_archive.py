"""Review a frozen candidate using the existing FE10 worker and complete failure replays.

Execute the original rust_archive.py CLI (including --jobs-file for any disjoint
retry chunks). Use audit for the finished initial run followed by all retries,
then compare for the two groups. Private selectors are never test evidence.
"""

import argparse
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from batch import BE, FE, INT, ROOT, git, read_pins, require
from scripts.build.common import digest
from verify_matrix import checked, expect

NUMBER = "010"
FRONT = "7b73c57cfefd52cd07a0a1e485b2f6ae6a04360f"
BACK = "cae2643a52434faa51f41bb3566dc2fc7e86dab3"
MAIN = "315a1e8b986f4692015035fe19a591ed0c86f46a"
TOOLKIT = "ac774c219f9d36ae92261214fadad30b060003a8"
PINS = {FE: FRONT, BE: BACK, "main": MAIN, INT: "8ec1d1c8f1942dbeb08b129007a86b12f44f91e9"}


def reviewed(pins, group, folder=None):
    """Resolve only complete, approved matrices. Never also authorize a B/D increment."""
    import observations as obs
    import rust_archive as driver

    require(group in ("C", "D"), "Expected C or D")
    require(
        pins == PINS,
        "Review changed candidate sources",
    )
    manifest = ROOT / f"integration/batches/{NUMBER}.json"
    require(
        manifest == manifest.resolve() and manifest.is_file() and pins == read_pins(manifest),
        "Candidate pins absent or different",
    )
    folder = folder or ROOT / "docs/acceptance" / NUMBER
    path = folder / "matrix.json"
    require(
        path == path.resolve() and path.is_file() and not (folder / "increment.json").exists(),
        "A complete matrix is required",
    )
    matrix, _ = obs.inputs_for(folder, pins)
    require(
        set(matrix["groups"]) == set("ABCD")
        and matrix["batch"] == obs.NUMBERS.get(NUMBER)
        and digest(path) == obs.MATRICES.get(matrix["batch"])
        and pins == {branch: item["commit"] for branch, item in matrix["branches"].items()}
        and digest(driver.RUNNER) == driver.WORKER_007,
        "Wrong matrix or worker",
    )
    require(
        git(ROOT, "rev-parse", f"{FRONT}:scripts/frontend_acceptance").decode().strip() == TOOLKIT,
        "Review the candidate test toolkit",
    )
    return matrix


def definitions(pins):
    """Use this candidate's own pair scripts, FE10 archive and reviewed nearby cases."""
    import archive_triage as tr
    import observations as obs

    require(
        pins == PINS
        and git(ROOT, "rev-parse", f"{FRONT}:scripts/frontend_acceptance").decode().strip() == TOOLKIT,
        "Review changed candidate definitions",
    )
    jobs = tr.source(pins)
    require(
        jobs.keys() == obs.archived_jobs(FRONT)["rust"] and all(j.number == NUMBER for j in jobs.values()),
        "Different Rust task identities",
    )
    _, ws, _ = obs.definitions(ROOT / "docs/comparison/001", include_units=False)
    ids = {w["W"] for w in ws}
    require(all(set(job.expected) <= ids for job in jobs.values()), "Unknown FE10 W")
    return jobs, ids


def complete(history, expected):
    """Every original failure, and no other input, must have precisely one retry."""
    require(history.keys() == expected and history, "Wrong initial task set")
    failures = set()
    for name, series in history.items():
        require(series and series[0][1]["run"] == 1, "No first attempt")
        for _, row in series:
            require(row["job"] == name and row["status"] in ("observed", "failed"), "Wrong result")
        if series[0][1]["status"] == "failed":
            require(len(series) == 2 and series[1][1]["run"] > 1, "Missing or repeated retry")
            failures.add(name)
        else:
            require(len(series) == 1, "Retry after an observation")
    return failures


def load_archive(folder, group, matrix, pins, jobs, ids):
    import archive_triage as tr
    import observations as obs
    import rust_archive as driver

    require(group in ("C", "D"), "Expected C or D")
    history = obs.archive(folder, group, matrix, pins, False, ids)
    summary = expect(checked(folder / "summary.json"), worker=driver.WORKER_007)
    tr.verify(history, jobs)
    failures = complete(history, jobs.keys())
    require(sum(r["received"] for r in summary["runs"][1:]) == len(failures), "Mismatched retry chunks")
    return history


def separate(output, retry, sources):
    require(
        output == output.resolve()
        and not output.exists()
        and retry == retry.resolve()
        and not retry.is_relative_to(ROOT)
        and not output.is_relative_to(retry)
        and not retry.is_relative_to(output)
        and not any(d.is_relative_to(p.resolve()) for p in sources for d in (output, retry)),
        "Use fresh separate output and private retry locations",
    )


def audit(a):
    """Revalidate all old-format raw artifacts before promoting a complete replay."""
    import rust_archive_results as results

    pins = read_pins(a.pins)
    matrix = reviewed(pins, a.group)
    jobs, ids = definitions(pins)
    dest, retry = a.dest.absolute(), a.retry_dir.absolute()
    separate(dest, retry, (a.matrix, a.checkout))
    name = "retry-" + a.group + ".txt"
    retry.mkdir(mode=0o700, exist_ok=True)
    require(not (retry / name).exists() and not (retry / name).is_symlink(), "Keep preceding selections")
    # Neither public file is exposed if a partial or overlapping chunk escaped
    # the stock auditor's intentionally more permissive incremental policy.
    with TemporaryDirectory(dir=dest.parent) as stage, TemporaryDirectory(dir=retry) as private:
        source = Path(stage) / "audited"
        args = argparse.Namespace(**(vars(a) | dict(partial=False, dest=source, retry_dir=Path(private))))
        results.main(args)
        history = load_archive(source, a.group, matrix, pins, jobs, ids)
        expected = sorted(k for k, v in history.items() if v[-1][1]["status"] == "failed")
        selector = (Path(private) / name).read_bytes()
        require(selector == "".join(k + "\n" for k in expected).encode(), "Different pending selection")
        with (retry / name).open("xb") as out:
            out.write(selector)
        source.rename(dest)


def compare(a):
    """Enforce full, disjoint failure replays before the shared candidate classifier."""
    import archive_triage as tr

    folder = a.evidence.absolute()
    pins = read_pins(a.pins)
    matrix = reviewed(pins, "C", folder)
    jobs, ids = definitions(pins)
    groups = {g: folder / f"archive-{g}" for g in "CD"}
    for g, path in groups.items():
        load_archive(path, g, matrix, pins, jobs, ids)
    tr.run(
        argparse.Namespace(
            pins=a.pins,
            evidence=folder,
            c=groups["C"],
            d=groups["D"],
            out=a.dest,
            retry_dir=a.retry_dir,
            with_python=a.with_python,
            partial=False,
            partial_controls=False,
        )
    )


def main():
    os.umask(0o077)
    require(
        __debug__ and os.geteuid() != 0 and sys.prefix != sys.base_prefix, "Use the locked unprivileged lab"
    )
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parts = parser.add_subparsers(required=True)
    for command, keys in (
        (audit, ("pins", "matrix", "checkout", "dest")),
        (compare, ("pins", "evidence", "dest")),
    ):
        child = parts.add_parser(command.__name__, allow_abbrev=False)
        for key in keys:
            child.add_argument(key, type=Path)
        child.add_argument("--retry-dir", type=Path, required=True)
        if command == audit:
            child.add_argument("group", choices=("C", "D"))
            child.add_argument("runs", type=Path, nargs="+")
            child.add_argument("--pilot", type=Path, action="append", default=[])
        else:
            child.add_argument("--with-python", action="store_true")
        child.set_defaults(run=command)
    args = parser.parse_args()
    args.run(args)


if __name__ == "__main__":
    main()
