"""INT-029. Run from a private 017-regression checkout. Never change the served Web."""

import argparse
from hashlib import sha256
import os
from pathlib import Path

from batch import require
import candidate_transitions as candidate
from transition_fixture import REGISTRY, replace
import transition_review as review
import upload_transport as upload

# Counts only. A late layout error must not disappear behind successful storage.
SAMPLE = """
  page.on('pageerror', () => {
    report.dimensions ??= []
    report.dimensions.push(report.checks.length)
  })
"""
GEOMETRY = """
      report.geometry = await page.evaluate(() => {
        const root = document.documentElement
        const control = document.querySelector('.attachment-upload-toggle')
        const box = control?.getBoundingClientRect()
        return {width: innerWidth, height: innerHeight, overflow: root.scrollWidth - root.clientWidth,
                onScreen: !!box && box.left >= 0 && box.right <= innerWidth &&
                          box.top >= 0 && box.bottom <= innerHeight && box.width > 0 && box.height > 0}
      })
"""


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("group", choices=("A", "C"))
    parser.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    parser.add_argument("--relay", action="store_true")
    args = parser.parse_args()
    args.suite = upload.SUITE
    matrix = args.matrix.resolve(strict=True)
    version, target, files, meta = candidate.binding(matrix, args.group, args.suite)
    require(candidate.NUMBER == "017", "Apply the reviewed 017 service and regression patches")
    observed = upload.project(files, args.relay)
    anchor = "  const page = await context.newPage()"
    text = replace(observed[REGISTRY].decode(), anchor, anchor + SAMPLE)
    final = "report.transport = await sample(page)"
    observed[REGISTRY] = replace(text, final, final + GEOMETRY).encode()
    meta.update(relay=args.relay, observed={k: sha256(v).hexdigest() for k, v in observed.items()})
    rows = review.execute(
        args, matrix, args.folder.absolute(), version, target, observed, meta, [(None, "webkit", "touch")]
    )
    return int(not rows[0]["passed"])


if __name__ == "__main__":
    raise SystemExit(main())
