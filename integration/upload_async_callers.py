"""Add async parent frames to the isolated H086 observer without changing the application."""

import argparse
import os
from pathlib import Path

from batch import require
from candidate_controls import bound
import upload_callers as probe


def asynchronous(data, chunk):
    text = probe.edit(data, chunk).decode()
    start = "      await session.send('Network.enable')"
    find = "        const frames = initiator.stack?.callFrames || []"
    require(text.count(start) == 1 and text.count(find) == 1, "Review the stack observer")
    markers = """      await session.send('Debugger.enable')
      await session.send('Debugger.setAsyncCallStackDepth', { maxDepth: 10 })
"""
    frames = """        const frames = []
        for (let trace = initiator.stack; trace; trace = trace.parent) frames.push(...trace.callFrames)"""
    return text.replace(start, markers + start).replace(find, frames).encode()


if __name__ == "__main__":
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("number", choices=probe.ASSETS)
    p.add_argument("matrix", type=Path)
    p.add_argument("folder", type=Path)
    p.add_argument("--attempts", type=int, choices=(1, 5), default=5)
    a = p.parse_args()
    bound(probe.launch, edit=asynchronous, __file__=__file__)(
        a.number, a.matrix.resolve(strict=True), a.folder.absolute(), a.attempts
    )
