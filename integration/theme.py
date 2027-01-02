"""015 D · repeat only the original tab mock twice, then observe its first system selection."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

from batch import FE, ROOT, require
from evidence import checked_group, context
from frontend_increment import RECORDS, reviewed
from scripts.build.artifacts import manifest
from scripts.build.common import digest
from terminal_review import project, sandbox

BOOK = ROOT / "docs/acceptance/015"
BATCH = "0473f8a49d074471a0d1d93717979cee"
RUN = "20261230T055446Z-d81ff7b205564b60a7e3579551d86b2e"
LOG = "3d1f4777ef5fe492066092539df5fa09ef241b1de63fb7eba89382cf165f42ee"
ARCHIVE = "21f2f187ae35c7873deedfeb4baea55926ad078b758a5e8ab8a4421a105ef0d8"
ENGINE = "41ff61e6e65b8d16b40631f4f094b46ec02f1a0f5375ae477c1d478f1fc2d89d"
SCRIPT = "dd174e2e7f14104e2493972e2bc5846fc5e5e00aa734331a3495cc2302ec7b44"
NAME = "tests/tab-sessions.mjs"
PASS = "PASS shared login, explicit replacement, logout and startup chromium"
TAG = "INT theme "
START = """  await first.emulateMedia({ colorScheme: 'dark' })
  await theme(first).selectOption('system')
  await assertTheme(first, 'dark')"""


def initial(raw, archived):
    require(sha256(raw).hexdigest() == LOG and sha256(archived).hexdigest() == ARCHIVE, "Changed archive")
    require(
        raw.count(archived.strip()) == 1
        and b"test-frontend: exit 1" in raw
        and b"> node tests/tab-sessions.mjs && node tests/theme.mjs" in archived
        and b"Node.js v22.23.5" in archived
        and PASS.encode() not in archived
        and mismatch(archived.decode(), NAME),
        "Wrong engineering failure",
    )
    return dict(
        batch=BATCH,
        run=RUN,
        exit=1,
        logSha256=LOG,
        browserSha256=ARCHIVE,
        call=330,
        assertion=280,
        expected="dark",
        actual="light",
    )


def mismatch(text, name):
    return all(
        p in text
        for p in (
            name + ":330:3",
            name + ":280:12",
            "actual: 'light'",
            "expected: 'dark'",
            "operator: 'strictEqual'",
        )
    )


# Add passive observers in a separate test file. Leave all conditions, waits,
# original mock replies and the entire sequence between lines 328 and 330 intact.
BEFORE = """  const network = []
  function operation(method, r) {
    if (new URL(r.url()).pathname === '/api/v2/appearance')
      network.push([method, r.method()])
  }
  const request = r => operation('start', r)
  const response = r => operation(String(r.status()), r.request())
  first.on('request', request)
  first.on('response', response)
  await first.evaluate(() => {
    const system = matchMedia('(prefers-color-scheme: dark)')
    const root = document.documentElement
    const scheme = document.querySelector('meta[name="color-scheme"]')
    const tint = document.querySelector('meta[name="theme-color"]')
    const rail = document.querySelector('.rail-theme-select')
    const start = performance.now()
    const events = []
    const value = v => ['light','dark','system'].includes(v) ? v : 'other'
    const sample = kind => events.push({
      kind, us: Math.round((performance.now()-start)*1000),
      media: system.matches ? 'dark' : 'light', select: value(rail.value),
      preference: value(history.state?.codexRcThemePreference),
      root: value(root.dataset.theme), scheme: value(scheme.content),
      tint: tint.content === '#030a11' ? 'dark' : tint.content === '#f5fbff' ? 'light' : 'other'
    })
    const changes = new MutationObserver(records => {
      const changed = [root, scheme, tint].map(el => Number(records.some(r => r.target === el)))
      sample('mutation-' + changed.join(''))
    })
    changes.observe(root, {attributeFilter:['data-theme']})
    for (const el of [scheme, tint]) changes.observe(el, {attributeFilter:['content']})
    const media = () => sample('media')
    const selected = () => sample('select')
    system.addEventListener('change', media)
    rail.addEventListener('change', selected, true)
    window.__reviewScheme = async () => {
      sample('after')
      for (const kind of ['frame1','frame2']) {
        await new Promise(resolve => requestAnimationFrame(resolve))
        sample(kind)
      }
      changes.disconnect()
      system.removeEventListener('change', media)
      rail.removeEventListener('change', selected, true)
      delete window.__reviewScheme
      return events
    }
    sample('initial')
  })
  let complete = false
  try {
"""
AFTER = """
    complete = true
  } finally {
    const events = await first.evaluate(() => window.__reviewScheme())
    first.off('request', request)
    first.off('response', response)
    console.log('INT theme ' + JSON.stringify({complete, events, network}))
  }"""


def observed(script):
    require(sha256(script).hexdigest() == SCRIPT, "Unexpected tab fixture")
    code = script.decode()
    require(code.count(START) == 1 and "\n".join(code.splitlines()[327:330]) == START, "Wrong selection")
    return code.replace(START, BEFORE + START + AFTER)


def trace(row):
    require(
        row.keys() == {"complete", "network", "events"} and type(row["complete"]) is bool, "Unknown trace"
    )
    require(
        type(row["network"]) is list
        and all(
            op in ("GET", "PUT") and (status == "start" or re.fullmatch("[1-5][0-9]{2}", status))
            for status, op in row["network"]
        ),
        "Unexpected operation",
    )
    kinds = []
    last = 0
    for r in row["events"]:
        require(
            r.keys() == {"kind", "us", "media", "select", "preference", "root", "scheme", "tint"}
            and type(r["us"]) is int
            and last <= r["us"]
            and r["media"] in ("light", "dark")
            and all(
                r[k] in ("light", "dark", "other", "system")
                for k in ("select", "preference", "root", "scheme", "tint")
            )
            and re.fullmatch("initial|media|select|after|frame[12]|mutation-[01]{3}", r["kind"]),
            "Unexpected observation",
        )
        last = r["us"]
        kinds.append(r["kind"])
    require(
        [k for k in kinds if k not in ("media", "select") and not k.startswith("mutation-")]
        == ["initial", "after", "frame1", "frame2"]
        and kinds[0] == "initial"
        and kinds[-1] == "frame2",
        "Missing observation boundary",
    )
    return row


def outcome(proc, timed):
    stdout = proc.stdout.decode().splitlines()
    error = proc.stderr.decode(errors="replace")
    name = "tests/tab-sessions-traced.mjs" if timed else NAME
    notes = [line[len(TAG) :] for line in stdout if line.startswith(TAG)]
    require(len(notes) <= int(timed), "Unexpected trace")
    result = dict(exit=proc.returncode, observed=timed, passed=False)
    if notes:
        result["observation"] = trace(json.loads(notes[0]))
    if proc.returncode == 0:
        require(
            not error
            and stdout == [TAG + s for s in notes] + [PASS]
            and (not timed or result.get("observation", {}).get("complete") is True),
            "Incomplete browser test",
        )
        result["passed"] = True
    else:
        lines = sorted({int(v) for v in re.findall(re.escape(name) + r":([0-9]+):[0-9]+", error)})
        result.update(lines=lines, failure="timeout" if proc.returncode == 124 else "other")
        if not timed and mismatch(error, name):
            result.update(failure="scheme", expected="dark", actual="light")
    return result


def run(root, log, output):
    os.umask(0o077)
    require(os.geteuid() and sys.prefix != sys.base_prefix and __debug__, "Use ordinary isolated venv")
    require(
        root == root.resolve(strict=True)
        and log == log.resolve(strict=True)
        and output == output.resolve()
        and not any(output.is_relative_to(x) for x in (ROOT, root, Path(sys.prefix))),
        "Use independent private paths",
    )
    pins, matrix = reviewed("015")
    source = context(root, pins)
    dest, proof = checked_group(root, source, "D")
    require(
        source[0]["batch"] == BATCH
        and source[1] == matrix["sources"]
        and proof["run"] == RUN
        and source[0]["branches"] == matrix["branches"]
        and all(proof[k] == matrix["groups"]["D"][k] for k in ("profile", "frontendSha256", "frontendFiles")),
        "Not the first 015 D engineering run",
    )
    archive = root / ".local/acceptance" / RUN / proof["profile"] / "test-frontend"
    archived = archive / "browser.log"
    require((archive / "browser.failed").is_file(), "Missing failure marker")
    browsers = root / ".local/builder/downloads/browsers"
    engine = browsers / "chromium_headless_shell-1254/chrome-headless-shell-linux64/chrome-headless-shell"
    require(digest(engine) == ENGINE, "Different browser")
    web = dest / "frontend/dist"
    tool = Path(__file__)
    report = dict(
        number="015",
        group="D",
        serviceTested=False,
        matrix=matrix["batch"],
        matrixSha256=RECORDS["015"],
        source=pins[FE],
        webSha256=proof["frontendSha256"],
        engine="chromium",
        revision=1254,
        browserSha256=ENGINE,
        scriptSha256=SCRIPT,
        first=initial(log.read_bytes(), archived.read_bytes()),
        toolSha256=digest(tool),
        repeats=[],
    )
    output.mkdir(mode=0o700)
    with TemporaryDirectory(dir=output) as folder:
        app = Path(folder) / "app"
        report["playwright"] = project(app, root, matrix, web)
        script = app / "frontend" / NAME
        timing = script.with_name("tab-sessions-traced.mjs")
        copy = observed(script.read_bytes())
        report["observationSha256"] = sha256(copy.encode()).hexdigest()
        for n in (1, 2, 3):
            timed = n == 3
            if timed:
                with timing.open("x") as f:
                    f.write(copy)
            selected = timing if timed else script
            proc = sandbox(
                output,
                [(app, "/app"), (browsers, "/browsers")],
                ["sh", "-c", 'cd frontend && exec node "$1"', "node", "tests/" + selected.name],
                timeout=100,
            )
            row = dict(index=n, **outcome(proc, timed))
            report["repeats"].append(row)
            with (output / f"round-{n}.json").open("x") as f:
                print(json.dumps(row, sort_keys=True), file=f)
            print(n, row["exit"], row["passed"], row.get("lines", []), flush=True)
        require(
            digest(script) == SCRIPT
            and digest(timing) == report["observationSha256"]
            and digest(log) == LOG
            and digest(archived) == ARCHIVE
            and digest(engine) == ENGINE
            and digest(tool) == report["toolSha256"]
            and manifest(web)["sha256"] == manifest(app / "frontend/dist")["sha256"] == report["webSha256"],
            "Changed input",
        )
    with (output / "theme.json").open("x") as f:
        print(json.dumps(report, sort_keys=True, indent=2), file=f)
    return int(any(not r["passed"] for r in report["repeats"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for param in ("engineering", "log", "output"):
        parser.add_argument(param, type=Path)
    args = parser.parse_args()
    sys.exit(run(args.engineering.absolute(), args.log.absolute(), args.output.absolute()))
