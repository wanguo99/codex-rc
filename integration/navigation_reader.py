"""Supplementary H064 read counters. Never change response data or the returned Promise."""

from hashlib import sha256
from pathlib import Path
import sys
from types import SimpleNamespace

from batch import require
from candidate_controls import bound
import navigation_stream as stream
import navigation_trace as trace

COUNTER = Path(__file__).with_suffix(".mjs")
NAMES = {
    "diag_" + k
    for k in (
        "get response fetchRejected beginBody finished typeError abortError syntaxError otherError aborted resourceFailedBefore resourceFailedDuring"
    ).split()
}
SERVICE = "h064-read-after-navigation"


def design():
    files, _ = stream.design()
    old = b"async function observe(page) {\n"
    new = old + COUNTER.read_bytes()
    p = b'            if path == "/" and host.calls("turn/start"):'
    source = files[stream.PYTHON]
    require(source.count(p) == 1 and files[trace.FILE].count(old) == 1, "Changed monitor boundaries")
    files[trace.FILE] = files[trace.FILE].replace(old, new)
    files[stream.PYTHON] = source.replace(
        p,
        b'            if reloading.is_set() and path.endswith("/limits"):\n                print("h064-read-after-navigation", file=sys.stderr, flush=True)\n'
        + p,
    )
    return files, {name: sha256(data).hexdigest() for name, data in files.items()}


def observations(raw, *args):
    audit = bound(trace.observations, EXTRA=trace.EXTRA | NAMES)
    entry = bound(stream.observations, trace=SimpleNamespace(observations=audit))(raw, *args)
    return dict(**entry, readsAfterNavigation=raw.splitlines().count(SERVICE.encode()))


if __name__ == "__main__":
    require(len(sys.argv) > 1 and sys.argv[1] in ("run", "publish"), "run or publish")
    task = stream.run if sys.argv.pop(1) == "run" else stream.publish
    sys.exit(bound(task, design=design, observations=observations, __file__=__file__)())
