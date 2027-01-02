"""Exercise the row-key drag change on 023 B's built UI with the synthetic workspace fixture."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from batch import FE, ROOT, git, read_pins, require
from browser_shutdown import stage
from candidate_controls import bound
from evidence import checked_group, context
from goal_flows import replace_once
from message_states import unique
import order_023 as driver
from preflight_probe_report import exact
from priority_018_web import outcome
from scripts.build.artifacts import manifest
from scripts.build.common import digest
import target_019_web
from web_lab import run_browser

FIXTURE = "rust-frontend/tests/workspace/session-selection.mjs"
SHA = "0dc9fb6cb9008f2b2edade78b707a5f4a291c2e2586581bfae00eb164ec371b0"
TITLES = [
    "session touch: swipe from avatar scrolls, hold text to reorder pinned accounts after returning",
    "session slots: dragging past another account moves its row and keeps identical IDs distinct",
    "W09-112/118: a burst measures only displaced rows, Escape cancels the queued frame without a write",
]
KEY = ("B", "drag", "chromium", "mixed")
SOURCE = """
async function verifySource(ctx, input) {
  const { page, versions } = ctx
  const evidence = await page.locator('.thread-list .thread-entry[data-thread-id="shared"]:not(.drag-preview)').evaluateAll(
    els => els.map(el=>({
        key: JSON.parse(el.dataset.sessionKey),
        marked: el.classList.contains('session-dragging'),
        slot: el.hasAttribute('data-drag-slot'),
        grabbing: getComputedStyle(el.querySelector('.thread-row')).cursor === 'grabbing'
    }))
  )
  assert.equal(evidence.length,2)
  for (const side of ['east','west']) {
    const moving = side === 'east'
    assert.deepEqual(evidence.find(x=>x.key[0]===side), {
      key:[side,versions[side].epoch,'shared'], marked:moving,slot:moving,grabbing:moving
    })
  }
  const ghost=page.locator('.drag-preview')
  assert.ok(await ghost.isVisible())
  assert.equal(await ghost.locator('.session-title-text').textContent(),'项目 A')
  console.log('SOURCE ' + input)
}
"""


def adapt(raw):
    require(sha256(raw).hexdigest() == SHA, "Changed drag fixture")
    body = raw.decode()
    for line, check in (
        ("      await page.locator('.session-dragging').waitFor()", "      await verifySource(ctx,'touch')"),
        (
            "    assert.ok((await center('项目 B'))[1] < middle[1] - 10)",
            "    await verifySource(ctx,'pointer')",
        ),
        (
            "    assert.equal(result.count, result.moved)",
            "    assert.equal(await page.locator('.session-dragging').count(),0)",
        ),
    ):
        body = replace_once(body, line, line + "\n" + check)
    return (body + SOURCE).encode()


def source(matrix):
    driver.source(matrix)
    pins = read_pins(driver.CONFIG)
    target, proof = checked_group(matrix, context(matrix, pins), "B")
    raw = git(ROOT, "show", pins[FE] + ":" + FIXTURE)
    return target, dict(
        batch=driver.waits.BATCH,
        pins=pins,
        groups={"B": {k: proof[k] for k in ("run", "frontendSha256", "binarySha256")}},
        fixture=SHA,
        probe=sha256(adapt(raw)).hexdigest(),
        runner=digest(Path(__file__)),
        serviceStarted=False,
    )


def receipt(folder, code):
    path = folder / "drag.log"
    require(path.resolve() == path and type(code) is int and code in (0, 1), "Unexpected drag run")
    text = path.read_text()
    require(re.findall(r"^1\.\.(\d+)$", text, re.M) == ["3"], "Incomplete TAP")
    counts = bound(outcome, SUITES={"drag": TITLES})("drag", text, code)
    hits = re.findall(r"^# SOURCE (.*)$", text, re.M)
    expected = [
        name for i, name in enumerate(["touch", "pointer"], 1) if i not in counts.get("failedTests", [])
    ]
    require(
        all(name in hits for name in expected)
        and hits == [item for item in ("touch", "pointer") if item in hits],
        "Missing or invalid drag-source observation",
    )
    return dict(state="failed" if code else "passed", tap=counts, hits=hits, exit=code, log=digest(path))


def execute(matrix, folder, browsers, journal):
    target, meta = source(matrix)
    journal.data.update(meta)
    journal.phase = "prepare"
    journal.save("running")
    with TemporaryDirectory(dir=folder) as tmp:
        src = stage(Path(tmp), target, matrix, meta["pins"])
        original = src / FIXTURE
        script = original.with_name("scope-hit.mjs")
        with script.open("xb") as file:
            file.write(adapt(original.read_bytes()))
        web = src / "rust-frontend/dist"
        checksum = meta["groups"]["B"]["frontendSha256"]
        require(
            manifest(web)["sha256"] == checksum and digest(script) == meta["probe"], "Wrong Web or script"
        )
        journal.phase = "probe"
        journal.emit(KEY, "started")
        pattern = "^(?:" + "|".join(map(re.escape, TITLES)) + ")$"
        cmd = [
            "node",
            "--test",
            "--test-concurrency=1",
            "--test-reporter=tap",
            "--test-name-pattern=" + pattern,
            script,
        ]
        code = run_browser(src, browsers, folder, "chromium", "drag", cmd).returncode
        require(manifest(web)["sha256"] == checksum, "Changed 023 Web")
        journal.emit(KEY, **receipt(folder, code))


def review(matrix, folder):
    _, meta = source(matrix)
    run = folder / "run.json"
    data = json.loads(run.read_bytes(), object_pairs_hook=unique)
    attempt = data["attempt"]
    require(re.fullmatch("[0-9a-f]{32}", attempt), "Wrong attempt")
    ledger = folder / "attempts.jsonl"
    rows = [json.loads(x, object_pairs_hook=unique) for x in ledger.read_bytes().splitlines()]
    record = receipt(folder, rows[-1]["exit"])
    label = dict(zip(driver.replay.FIELDS, KEY, strict=True))
    header = dict(label, attempt=attempt, phase="probe")
    exact(rows, [dict(header, state="started"), dict(header, **record)], "Changed drag observations")
    state = "failed" if record["exit"] else "finished"
    exact(
        data,
        dict(meta, state=state, phase="complete", attempt=attempt, inputs=[KEY]),
        "Changed drag candidate",
    )
    return dict(meta, attempt=attempt, source=digest(run), journal=digest(ledger), row=dict(label, **record))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--verify", action="store_true")
    a = parser.parse_args()
    matrix = a.matrix.resolve(strict=True)
    folder = a.folder.absolute()
    if not a.verify:
        invoke = bound(target_019_web.run, inputs=lambda _: [KEY], execute=execute)
        invoke(matrix, folder, (Path.home() / ".cache/ms-playwright").resolve(strict=True), ["chromium"])
    observed = review(matrix, folder)
    if a.verify:
        archive = ROOT / "docs/acceptance/023/order/drag.json"
        exact(json.loads(archive.read_bytes(), object_pairs_hook=unique), observed, "Changed drag receipt")
    else:
        with (folder / "drag.json").open("x") as f:
            print(json.dumps(observed, indent=2, sort_keys=True), file=f)
    print(observed["row"]["state"])
    raise SystemExit(observed["row"]["exit"])
