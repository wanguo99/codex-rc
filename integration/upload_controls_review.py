"""Recheck the isolated FE13 TAP receipts and export only the asserted call sequences."""

import argparse
import json
from pathlib import Path

import upload_controls as uc
from batch import FE, require
from scripts.build.common import digest

EARLY = "fe7fbacd54add111a6216c71d43192ed41f55d69afe619eca0268c1e5c0de975"
FIRST_FRAME = "a31fcd31f5f687e99c982fb3783950187378e1e829d18196d5507e110c4d3655"


def duplicate(data, test):
    tags = {7: "before", 8: "between", 10: "cancel", 319: "before"}
    require(test in tags, "Review new failure")
    title = uc.TITLE.removesuffix("before") + tags[test]
    blocks = data.split(f"not ok {test} - {title}\n")
    require(len(blocks) == 2, "Wrong case")
    body = blocks[1].split("  ...\n", 1)[0]
    expected = ["GET", "POST offer.txt", "GET"] if test == 8 else ["GET"]
    actual = [*expected, "GET"]

    def lines(items):
        return "".join(f"    {i}: '{name}'\n" for i, name in enumerate(items))

    diff = (
        "  expected:\n" + lines(expected) + "  actual:\n" + lines(actual) + "  operator: 'deepStrictEqual'\n"
    )
    require(
        body.count(diff) == 1 and body.count("  code: 'ERR_ASSERTION'") == 1, "Different request sequence"
    )
    return dict(case=tags[test], expected=expected, observed=actual)


def interrupted(folder, web):
    path = folder / "frames-chromium-1.log"
    require(
        digest(path) == FIRST_FRAME
        and digest(folder / "src" / uc.FRAME) == uc.FIXTURES[uc.FRAME]
        and uc.manifest(folder / "src/frontend/dist")["sha256"] == web
        and not (folder / "report.json").exists(),
        "Wrong interrupted input",
    )
    counts = uc.counts(path.read_text(), 0, uc.FRAME)
    return dict(
        sha256=FIRST_FRAME, counts=counts, tool=EARLY, expectedByEarlyReader=4, state="summary-rejected"
    )


def recheck(n, matrix, original, folder, first=None):
    require((first is not None) == (n == "011"), "Missing or unexpected frame evidence")
    _, proof, pins, receipt = uc.projection(n, matrix.resolve(strict=True))
    initial = uc.prior(original)
    require(
        initial == dict(**duplicate(original.read_text(), 319), tests=initial["tests"], sha256=uc.ORIGINAL),
        "Different FE13 result",
    )
    source = folder / "src"
    require(
        uc.manifest(source / "frontend/dist")["sha256"] == proof["frontendSha256"], "Difference in built Web"
    )
    jobs = [(uc.UPLOAD, e, i) for e in uc.ENGINES for i in (1, 2, 3)]
    if first:
        jobs.insert(0, (uc.FRAME, "node", 1))
    raw = json.loads((folder / "report.json").read_text())
    runs = []
    for (job, engine, i), item in zip(jobs, raw["runs"], strict=True):
        filename = "frames-chromium-1.log" if job == uc.FRAME else f"upload-{engine}-{i}.log"
        path = folder / filename
        require(
            digest(source / job) == uc.FIXTURES[job] and path.resolve() == path.absolute(), "Wrong test input"
        )
        code = item["exit"]
        require(type(code) is int, "Invalid exit")
        counts = uc.counts(path.read_text(), code, job)
        runs.append(
            dict(
                test=job,
                source=uc.FIXTURES[job],
                attempt=i,
                engine=engine,
                exit=code,
                sha256=digest(path),
                counts=counts,
            )
        )
    report = dict(
        batch=receipt["batch"],
        commit=pins[FE],
        group="B",
        run=proof["run"],
        web=proof["frontendSha256"],
        initial010=initial,
        scope="mock",
        runtime=False,
        runs=runs,
        tool=EARLY if n == "010" else digest(Path(uc.__file__)),
    )
    require(json.dumps(raw, sort_keys=True) == json.dumps(report, sort_keys=True), "Report did not replay")
    for item in runs:
        if item["exit"]:
            require(item["test"] == uc.UPLOAD, "Unexpected frame failure")
            path = folder / "upload-{}-{}.log".format(item["engine"], item["attempt"])
            item["assertions"] = [duplicate(path.read_text(), t) for t in item["counts"]["failedTests"]]
    if first:
        report["interruptedFrame"] = interrupted(first, report["web"])
    report["verifiedBy"] = digest(Path(__file__))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("number", choices=("010", "011"))
    for name in ("matrix", "original", "folder", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--interrupted", type=Path)
    a = parser.parse_args()
    report = recheck(a.number, a.matrix, a.original, a.folder, a.interrupted)
    with a.output.open("x") as out:
        print(json.dumps(report, sort_keys=True, indent=2), file=out)
    print(
        a.number,
        [(r["engine"], r["attempt"], r["counts"].get("failedTests")) for r in report["runs"] if r["exit"]],
    )


if __name__ == "__main__":
    main()
