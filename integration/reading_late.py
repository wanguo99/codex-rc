"""Defer all extra page observation until the original follow measurement has returned."""

import argparse
from hashlib import sha256
import os
from pathlib import Path

from batch import require
from candidate_controls import bound
import reading_frames as early


def late(raw):
    require(sha256(raw).hexdigest() == early.DRIVER, "Review changed program")
    code = raw.decode()
    marker = "  const followed = (await tail()) < 4"
    require(code.count(marker) == 1, "Changed tail check")
    # This leaves the original tail() call, scroll reads and five-frame wait in place.
    body = """  const distanceAtCheck = await tail()
  const followed = distanceAtCheck < 4
  const later = await pane.evaluate(async (el) => {
    const values = []
    for (let n = 0; n < 40; n++) {
      await new Promise(requestAnimationFrame)
      const height = el.scrollHeight
      const top = el.scrollTop
      const viewport = el.clientHeight
      values.push([height - top - viewport, height, top, viewport])
    }
    return values
  })
  console.log('DISTANCE ' + JSON.stringify({ atCheck: distanceAtCheck, frames: later }))"""
    return code.replace(marker, body).encode()


if __name__ == "__main__":
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("matrix", type=Path)
    p.add_argument("folder", type=Path)
    p.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    args = p.parse_args()
    bound(early.run, observe=late, __file__=__file__)(
        args.matrix.resolve(strict=True), args.folder.absolute(), args.browsers.resolve(strict=True)
    )
