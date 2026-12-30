"""Supplement CDP with an isolated in-page stack read. Do not change product code or responses."""

import argparse
import os
from pathlib import Path

from batch import require
from candidate_controls import bound
import upload_callers as probe


def light(data, chunk):
    text = probe.edit(data, chunk).decode()
    start = text.index("      const session = await page.context().newCDPSession(page)")
    end = text.index("      const sequence = []", start)
    script = (probe.HERE / "upload_stack.mjs").read_text().replace("__CHUNK__", chunk)
    # Keep the exact original assertion ahead of any additional await.
    old = "        console.log('CALLS ' + JSON.stringify({ event, sequence, callers }))\n"
    point = "        page.off('request', started)\n"
    update = point + "        const callers = await page.evaluate(() => window.uploadReadSites)\n" + old
    text = text[:start] + script + text[end:]
    require(text.count(old) == 1 and text.count(point) == 1, "Wrong call-count test")
    return text.replace(old, "").replace(point, update).encode()


if __name__ == "__main__":
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("number", choices=probe.ASSETS)
    p.add_argument("matrix", type=Path)
    p.add_argument("folder", type=Path)
    p.add_argument("--attempts", type=int, choices=(1, 5), default=5)
    a = p.parse_args()
    bound(probe.launch, edit=light, __file__=__file__)(
        a.number, a.matrix.resolve(strict=True), a.folder.absolute(), a.attempts
    )
