"""INT-100. Run the same delayed H064 after switching logins on the two frozen Web trees."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import sys

from ab024_services import BATCH, LOCK, PINS
from batch import FE, ROOT, git, read_pins, require
from evidence import checked_group, context
from prepare_matrix import extract
from scripts.build.artifacts import manifest
from scripts.build.common import digest
from timing_review import change
from web_lab import run_browser

ENTRY = "tests/fe13/late024.test.mjs"
TITLE = "INT-100 · an old H064 401 cannot invalidate a newly signed-in account"
ENGINES = ("chromium", "firefox", "webkit")


def setup(matrix, dest):
    os.umask(0o077)
    require(
        __debug__
        and os.geteuid()
        and sys.prefix != sys.base_prefix
        and dest == dest.resolve()
        and dest.is_relative_to(ROOT / ".local")
        and not dest.is_relative_to(matrix)
        and dest.parent.stat().st_uid == os.geteuid()
        and not dest.parent.stat().st_mode & 0o077
        and Path(os.environ["TMPDIR"]).resolve(strict=True) == dest.parent,
        "Use a fresh private path and venv",
    )
    require(digest(PINS) == LOCK, "Different batch")
    pins = read_pins(PINS)
    frame = context(matrix, pins)
    require(frame[0]["batch"] == BATCH, "Wrong freeze")
    public = json.loads((ROOT / "docs/acceptance/024/matrix.json").read_bytes())
    groups = {g: checked_group(matrix, frame, g) for g in "AB"}
    require(
        public["batch"] == BATCH and {g: v for g, (_, v) in groups.items()} == public["groups"],
        "Wrong programs",
    )
    return pins, groups


def fixture(pins):
    data = git(ROOT, "show", pins[FE] + ":rust-frontend/tests/fe13/quota-auth.test.mjs")
    require(
        sha256(data).hexdigest() == "0109cd2d8f8e775dbb53362ff3f55303a24a2da9e298d2174ad9ef80877e482e",
        "Changed case",
    )
    s = change(
        data.decode(),
        "        window.oldQuota = init.signal",
        """        window.oldQuota = init.signal
        window.oldDevice = init.method === 'GET' && init.headers['X-RC-Device'] === 'fixture-device'""",
    )
    s = change(
        s,
        "        await new Promise((resolve) => (window.releaseOld = resolve))",
        """        await new Promise((resolve) => (window.releaseOld = resolve))
        window.oldResponded = true""",
    )
    return (
        change(
            s,
            "    ctx.controls.secondAccount = true",
            """    const next = page.waitForResponse(async (r) => {
      if (!new URL(r.url()).pathname.endsWith('/auth/session') || r.status() !== 200) return false
      const row = await r.json()
      return row.authenticated && row.user.id === 'other-user' && row.deviceId === 'other-device' &&
        row.workspace.id === 'other-workspace'
    })
    ctx.controls.secondAccount = true""",
        )
        .replace(
            "    await empty.waitFor()",
            """    await empty.waitFor()
    await next
    assert.ok(await page.evaluate(() => window.oldDevice && !window.oldResponded))""",
        )
        .replace(
            "    assert.ok(await empty.isVisible())",
            """    assert.ok(await empty.isVisible())
    assert.ok(await page.evaluate(() => window.oldResponded))
    assert.deepEqual([ctx.settingsWrites,ctx.commandWrites],[[],[]])""",
        )
        .encode()
    )


def prepare(pins, group, target, root, deps):
    source = pins["main"] + ":frontend" if group == "A" else pins[FE] + ":rust-frontend"
    extract(ROOT, source, root)
    require(digest(root / "package-lock.json") == digest(deps / "package-lock.json"), "Wrong dependency lock")
    shutil.copytree(deps / "node_modules", root / "node_modules", symlinks=True)
    shutil.copytree(target / "frontend/dist", root / "dist")
    script = root / ENTRY
    script.parent.mkdir(exist_ok=True)
    with script.open("xb") as f:
        f.write(fixture(pins))


def run(matrix, dest, deps, read):
    pins, groups = setup(matrix, dest)
    if not read:
        dest.mkdir()
    tasks = []
    for g, (target, proof) in groups.items():
        root = dest / g
        if not read:
            prepare(pins, g, target, root, deps / g / "frontend")
        require((root / ENTRY).read_bytes() == fixture(pins), "Wrong page case")
        require(manifest(root / "dist")["sha256"] == proof["frontendSha256"], "Wrong Web")
        tasks.extend((g, e) for e in ENGINES)

    def task(item):
        g, e = item
        label = g + "-" + e
        status = dest / (label + ".exit")
        log = dest / (label + ".log")
        if not read:
            args = ["node", "--test", "--test-reporter=tap", "--test-name-pattern=an old H064 401", ENTRY]
            code = run_browser(
                dest / g, Path.home() / ".cache/ms-playwright", dest, e, label, args
            ).returncode
            status.write_text(str(code))
        lines = log.read_text().splitlines()
        ok = status.read_text() == "0" and all(
            x in lines for x in ["ok 1 - " + TITLE, "1..1", "# pass 1", "# fail 0", "# skipped 0"]
        )
        print(label, ok, digest(log), flush=True)
        return dict(label=label, passed=ok, sha256=digest(log), exit=int(status.read_text()))

    with ThreadPoolExecutor(max_workers=2) as pool:
        rows = list(pool.map(task, tasks))
    record = dict(
        pins=pins,
        batch=BATCH,
        tool=digest(Path(__file__)),
        case=sha256(fixture(pins)).hexdigest(),
        builds={g: p for g, (_, p) in groups.items()},
        rows=rows,
    )
    path = dest / "results.json"
    if read:
        require(json.loads(path.read_bytes()) == record, "Changed late-login output")
    else:
        with path.open("x") as h:
            json.dump(record, h, indent=2, sort_keys=True)
    print(digest(path))
    return int(not all(r["passed"] for r in rows))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--deps", type=Path)
    cli.add_argument("--read", action="store_true")
    arg = cli.parse_args()
    raise SystemExit(run(arg.matrix.resolve(strict=True), arg.output.absolute(), arg.deps, arg.read))
