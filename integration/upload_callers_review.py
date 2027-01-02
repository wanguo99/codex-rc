"""Keep the original assertions and distinguish a shared control refresh from the upload check."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from batch import FE, ROOT, git, require
from scripts.build.common import digest
import upload_async_callers
import upload_callers as lab
import upload_controls as uc
import upload_stack

MODES = {
    "network": lab,
    "async": upload_async_callers,
    "asyncRepeat": upload_async_callers,
    "stack": upload_stack,
}
SITES = {
    (6485, 7515): "unresolved",
    (6485, 7515, 4874, 7768, 33385, 33856): "readProjectDirectory",
    (6485, 7515, 4874, 7768, 33385, 34996): "readCommandControl",
    (6485, 7515, 4868, 33379, 33850): "readProjectDirectory",
    (6485, 7515, 4868, 33379, 34977): "readCommandControl",
}


def site(stack, mode):
    require(stack and all(type(i) is int for i in stack) and tuple(stack) in SITES, "Unreviewed caller")
    require(
        len(stack) == {"network": 2, "async": 6, "asyncRepeat": 6, "stack": 5}[mode], "Wrong sampling mode"
    )
    return SITES[tuple(stack)]


def observations(data, result, mode):
    rows = [json.loads(line[len("# CALLS ") :]) for line in data.splitlines() if line.startswith("# CALLS ")]
    require([row["event"] for row in rows] == list(lab.CASES), "Wrong cases or order")
    failed = result.get("failedTests", [])
    require(all(7 <= index <= 10 for index in failed), "Check a different assertion")
    exported = []
    for i, row in enumerate(rows, 7):
        event = row["event"]
        expected = ["GET", "POST offer.txt", "GET"] if event == "between" else ["GET"]
        observed = row["sequence"]
        require(observed == (expected + ["GET"] if i in failed else expected), "Different traffic")
        if i in failed:
            block = data.split(f"not ok {i} - " + uc.TITLE.removesuffix("before") + event + "\n")
            require(len(block) == 2, "Wrong test title")

            def ordered(items):
                return "".join(f"    {i}: '{item}'\n" for i, item in enumerate(items))

            detail = (
                "  expected:\n"
                + ordered(expected)
                + "  actual:\n"
                + ordered(observed)
                + "  operator: 'deepStrictEqual'\n"
            )
            require(detail in block[1].split("  ...\n", 1)[0], "Different assertion")
        callers = [site(stack, mode) for stack in row["callers"]]
        require(observed.count("GET") == len(callers), "Different number of observed calls")
        exported.append(
            dict(
                case=event, passed=i not in failed, sequence=observed, callers=callers, frames=row["callers"]
            )
        )
    return exported


def verify_fixture(src, dist, n, pins, mode):
    name = lab.check_chunk(dist, n)
    data = git(ROOT, "show", pins[FE] + ":rust-" + uc.UPLOAD)
    edits = {
        "network": lab.edit,
        "async": upload_async_callers.asynchronous,
        "asyncRepeat": upload_async_callers.asynchronous,
        "stack": upload_stack.light,
    }
    expected = edits[mode](data, name)
    require((src / uc.UPLOAD).read_bytes() == expected, "Unexpected instrumentation")
    text = (dist / "assets" / name).read_text().split("\n")[1].encode("utf-16-le")
    for col, token in (
        (33379, 'await pt(mt(t)+"/control",n)'),
        (33850, "await vo(e,t)).thread.cwd"),
        (34977, "await Promise.all([vo(t,n),bo(t,n),this.listEnvironments(n)])"),
    ):
        require(text[2 * col :].startswith(token.encode("utf-16-le")), "Different await site")
    return sha256(expected).hexdigest()


def verify(root, mode, n, proof, pins, batch):
    require(
        root.resolve() == root.absolute() and not root.resolve().is_relative_to(ROOT), "Private logs only"
    )
    src = root / "src"
    dist = src / "frontend/dist"
    require(uc.manifest(dist)["sha256"] == proof["frontendSha256"], "Different built product")
    fixture = verify_fixture(src, dist, n, pins, mode)
    meta = dict(
        number=n,
        run=proof["run"],
        web=proof["frontendSha256"],
        batch=batch,
        driver=digest(Path(MODES[mode].__file__)),
        fixture=fixture,
        attempts=5,
    )
    require(json.loads((root / "source.json").read_text()) == meta, "Different inputs")
    records = []
    for i in range(1, 6):
        path = root / f"probe-{i}.log"
        code = json.loads((root / f"probe-{i}.exit").read_text())
        require(type(code) is int and path.absolute() == path.resolve(), "Changed attempt")
        data = path.read_text()
        counts = uc.counts(data, code, uc.UPLOAD)
        rows = observations(data, counts, mode)
        records.append(dict(attempt=i, log=digest(path), exit=code, tap=counts, observations=rows))
    return dict(source=meta, replays=records)


def review(n, matrix, folders):
    _, proof, pins, pub = uc.projection(n, matrix.resolve(strict=True))
    require(len({folder.resolve() for folder in folders}) == len(MODES), "Cannot reuse an attempt")
    reports = {
        k: verify(root, k, n, proof, pins, pub["batch"]) for k, root in zip(MODES, folders, strict=True)
    }
    for mode, r in reports.items():
        rows = [row for run in r["replays"] for row in run["observations"]]
        print(
            n,
            mode,
            len(rows),
            sum(not row["passed"] for row in rows),
            dict(Counter(k for x in rows for k in x["callers"])),
        )
    return dict(
        scope="chromium-mock",
        runtime=False,
        asset=lab.ASSETS[n],
        fixture=uc.FIXTURES[uc.UPLOAD],
        commit=pins[FE],
        reader=digest(Path(__file__)),
        modes=reports,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("number", choices=lab.ASSETS)
    p.add_argument("matrix", type=Path)
    p.add_argument("folders", type=Path, nargs=4)
    p.add_argument("out", type=Path)
    a = p.parse_args()
    report = review(a.number, a.matrix, a.folders)
    with a.out.open("x") as out:
        print(json.dumps(report, sort_keys=True, indent=2), file=out)
