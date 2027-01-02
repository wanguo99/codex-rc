"""Observe only the three H086 call sites in the frozen Chromium workbench bundles."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

from batch import require
from scripts.build.common import digest
import upload_controls as uc

HERE = Path(__file__).parent
ASSETS = {
    "010": ("RcApp-NP_I_nWm.js", "0817c91bd0d931b86c3cc921e30715b30528fd7a2e273aff505c6855d2433370"),
    "011": ("RcApp-BNjiJoGt.js", "15a7d205445c38a9bc0a23c3f80399d06a6e27be9118a87c8f282a583f37f791"),
}
CASES = ("before", "between", "other thread", "cancel")
SITES = {33009: "readInteractions", 33856: "readProjectDirectory", 34996: "readCommandControl"}


def edit(data, chunk):
    require(sha256(data).hexdigest() == uc.FIXTURES[uc.UPLOAD], "Changed fixture")
    text = data.decode()
    script = (HERE / "upload_callers.mjs").read_text().replace("__CHUNK__", chunk)
    a = "      const sequence = []\n"
    b = "        assert.deepEqual(sequence, batch ? "
    report = "        console.log('CALLS ' + JSON.stringify({ event, sequence, callers }))\n"
    require(text.count(a) == 1 and text.count(b) == 1, "Changed observer locations")
    return text.replace(a, script + a).replace(b, report + b).encode()


def check_chunk(dist, n):
    name, checksum = ASSETS[n]
    path = dist / "assets" / name
    require(digest(path) == checksum, "Changed Web bundle")
    line = path.read_text().split("\n")[1].encode("utf-16-le")
    anchors = {
        33009: "return await vo(e,t),n",
        33856: "return(await vo(e,t)).thread.cwd",
        34996: "Promise.all([vo(t,n),bo(t,n),this.listEnvironments(n)])",
    }
    for col, anchor in anchors.items():
        start = 2 * (col - anchor.index("vo("))
        require(line[start:].startswith(anchor.encode("utf-16-le")), "Changed H086 caller")
    return name


def launch(n, matrix, folder, attempts):
    require(os.geteuid() and sys.prefix != sys.base_prefix and __debug__, "Use private venv")
    browsers = (Path.home() / ".cache/ms-playwright").resolve(strict=True)
    require(
        folder.resolve() == folder
        and not any(folder.is_relative_to(p) for p in (browsers, matrix, uc.ROOT, Path(sys.prefix))),
        "Private only",
    )
    target, proof, pins, receipt = uc.projection(n, matrix)
    source, dist = uc.setup_web(folder, matrix, pins, target, "B")
    test = source / uc.UPLOAD
    code = edit(test.read_bytes(), check_chunk(dist, n))
    test.write_bytes(code)
    for i in range(attempts):
        require(
            test.read_bytes() == code and uc.manifest(dist)["sha256"] == proof["frontendSha256"],
            "Driver or Web changed",
        )
        label = f"probe-{i + 1}"
        result = uc.run_browser(
            source,
            browsers,
            folder,
            "chromium",
            label,
            ["node", "--test", "--test-reporter=tap", "--test-concurrency=1", uc.UPLOAD],
        )
        (folder / (label + ".exit")).write_text(str(result.returncode))
        data = (folder / (label + ".log")).read_text()
        print(i + 1, uc.counts(data, result.returncode, uc.UPLOAD).get("failedTests", []), flush=True)
    with (folder / "source.json").open("x") as f:
        print(
            json.dumps(
                dict(
                    number=n,
                    run=proof["run"],
                    web=proof["frontendSha256"],
                    batch=receipt["batch"],
                    driver=digest(Path(__file__)),
                    fixture=digest(test),
                    attempts=attempts,
                )
            ),
            file=f,
        )


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("number", choices=ASSETS)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--attempts", type=int, choices=(1, 5), default=5)
    args = parser.parse_args()
    launch(args.number, args.matrix.resolve(strict=True), args.folder.absolute(), args.attempts)
