"""Keep the five-frame WebKit result, then observe the distance to the end for 40 frames."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

from batch import FE, ROOT, git, require
from candidate_controls import NUMBER, sources
import load_lab as lab
from scripts.build.common import digest

HERE = Path(__file__).parent
TEST = "tests/timeline-performance.mjs"
DRIVER = "5774648835c2d53afca9491e4d96f50fbff35d131729f90ca87c9f279a03627f"


def observe(raw):
    require(sha256(raw).hexdigest() == DRIVER, "Review changed reading fixture")
    text = raw.decode()
    before = "  if (!jumped) await latest.click()"
    verdict = "  const followed = (await tail()) < 4"
    require(text.count(before) == text.count(verdict) == 1, "Wrong reading sites")
    added = """  const atCheck = await pane.evaluate((el) => {
    const s = window.tailSampling
    if (!s || el !== document.querySelector('.transcript')) throw new Error('Missing observation')
    return [s.frames.length, ...s.measure()]
  })
  const followed = atCheck[1] < 4
  const extra = await page.evaluate(async () => {
    const state = window.tailSampling
    for (let i = 0; i < 40; i++) await new Promise(requestAnimationFrame)
    state.stop = true
    return state.frames
  })
  console.log('DISTANCE ' + JSON.stringify({ atCheck, frames: extra }))"""
    return (
        text.replace(before, (HERE / "reading_frames.mjs").read_text() + before)
        .replace(verdict, added)
        .encode()
    )


def run(matrix, folder, browsers):
    pins, pub, src = sources(NUMBER, matrix)
    require(os.geteuid() and sys.prefix != sys.base_prefix and __debug__, "Use an isolated venv")
    require(
        folder == folder.resolve()
        and not any(folder.is_relative_to(p) for p in (ROOT, matrix, browsers, Path(sys.prefix))),
        "Private only",
    )
    programs = {g: lab.checked_group(matrix, src, g) for g in "AB"}
    require(all(row == pub["groups"][g] for g, (_, row) in programs.items()), "Wrong original assets")
    builds = {g: target / "frontend/dist" for g, (target, _) in programs.items()}
    folder.mkdir(mode=0o700)
    root, _ = lab.prepare(folder, programs["B"][0], src[0], "B", matrix, browsers)
    test = root / "frontend" / TEST
    raw = git(ROOT, "show", pins[FE] + ":rust-frontend/" + TEST)
    require(test.read_bytes() == raw, "Wrong workbench program")
    edited = observe(raw)
    test.write_bytes(edited)
    with (folder / "observations.jsonl").open("x") as stream:
        for i, group in enumerate("ABBA", 1):
            target = folder / str(i)
            target.mkdir(mode=0o700)
            require(
                test.read_bytes() == edited
                and all(
                    lab.manifest(path)["sha256"] == pub["groups"][g]["frontendSha256"]
                    for g, path in builds.items()
                ),
                "Input changed",
            )
            row = lab.test(root / "frontend", "webkit", "timeline", group, None, target, builds, browsers)
            row.update(
                attempt=i, batch=pub["batch"], run=pub["groups"][group]["run"], tool=digest(Path(__file__))
            )
            print(json.dumps(row, sort_keys=True), file=stream, flush=True)


if __name__ == "__main__":
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("folder", type=Path)
    cli.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    a = cli.parse_args()
    run(a.matrix.resolve(strict=True), a.folder.absolute(), a.browsers.resolve(strict=True))
