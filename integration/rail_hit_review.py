"""Observe short viewport hit tests inside the original W03-128 and W24-596 rail assertions."""

import argparse
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from batch import FE, ROOT, git, read_pins, require
from browser_shutdown import stage
from evidence import checked_group, context
from scripts.build.artifacts import manifest
from scripts.build.common import digest
import supplement_018_focus as focus
import supplement_018_focus_save as save
from verify_matrix import checked
from web_lab import run_browser

# Capture in the same evaluation as the focus assertion, before the page changes.
POINT = """const r = e.getBoundingClientRect()"""
DETAIL = """
        const x = r.x + r.width / 2, y = r.y + r.height / 2
        const hit = document.elementFromPoint(x, y)
        const clip = []
        for (let p=e.parentElement; p; p=p.parentElement) {
          const b = p.getBoundingClientRect(), s = getComputedStyle(p)
          if (s.overflowY !== 'visible' && (y < b.top || y >= b.bottom))
            clip.push([Math.round(b.top),Math.round(b.bottom),p.scrollTop,p.scrollHeight,p.clientHeight])
        }
        return {rect:[r.x,r.y,r.width,r.height], viewport:[innerWidth,innerHeight],
          inside: x>=0 && x<innerWidth && y>=0 && y<innerHeight, clip,
          active: document.activeElement === e, inert: !!e.closest('[inert]'),
          disabled: e.matches(':disabled'), hit:e.contains(hit), found:!!hit, focused:(
"""


def instrument(script):
    for start, change in (
        ("const focused = await expected.evaluate", "const probe = await expected.evaluate"),
        (POINT + "\n        return (", POINT + DETAIL),
        (
            "\n        )\n      })\n      if (!focused)",
            """
        )}
      })
      const focused = probe.focused
      if (id.endsWith('.short')) console.log('POINT ' + JSON.stringify({id, ...probe}))
      if (!focused)""",
        ),
    ):
        require(script.count(start) == 1, "Changed 018 hit test")
        script = script.replace(start, change)
    return focus.instrument(script)


def run(matrix, dest, batch):
    os.umask(0o077)
    require(
        os.geteuid()
        and __debug__
        and sys.prefix != sys.base_prefix
        and dest == dest.resolve()
        and dest.is_relative_to(ROOT / ".local")
        and not dest.is_relative_to(matrix)
        and dest.parent.stat().st_mode & 0o077 == 0,
        "Private scratch required",
    )
    pins = read_pins(ROOT / f"integration/batches/{batch}.json")
    source = context(matrix, pins)
    target, proof = checked_group(matrix, source, "A")
    public = checked(ROOT / f"docs/acceptance/{batch}/matrix.json")
    require(public["batch"] == source[0]["batch"] and proof == public["groups"]["A"], "Wrong product")
    dest.mkdir()
    browsers = (Path.home() / ".cache/ms-playwright").resolve(strict=True)
    with TemporaryDirectory(dir=dest) as tmp:
        src = stage(Path(tmp), target, matrix, pins)
        path = src / "rust-frontend/tests" / focus.RAIL
        require(
            digest(path) == focus.HISTORICAL[focus.RAIL]
            and path.read_bytes() == git(ROOT, "show", f"{pins[FE]}:rust-frontend/tests/{focus.RAIL}"),
            "Unexpected original rail script",
        )
        path.write_text(instrument(path.read_text()))
        jobs = [(e, e, path.name) for e in focus.ENGINES]
        if batch == "019":
            jobs.extend(save.scenarios(path.parent))
        for label, engine, script in jobs:
            require(manifest(path.parents[1] / "dist")["sha256"] == proof["frontendSha256"], "Wrong Web")
            proc = run_browser(src, browsers, dest, engine, label, ["node", str(path.parent / script)])
            print(label, proc.returncode, flush=True)
            with (dest / "runs.jsonl").open("a") as f:
                print(
                    json.dumps(
                        dict(
                            engine=engine,
                            exit=proc.returncode,
                            script=digest(path.parent / script),
                            run=proof["run"],
                            log=digest(dest / f"{label}.log"),
                        )
                    ),
                    file=f,
                )
    require(
        all(x["exit"] == 0 for x in map(json.loads, (dest / "runs.jsonl").read_text().splitlines())),
        "One or more original browser assertions failed. Retain raw logs.",
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("dest", type=Path)
    cli.add_argument("--batch", choices=("018", "019"), default="018")
    args = cli.parse_args()
    run(args.matrix.resolve(strict=True), args.dest, args.batch)
