"""INT-063. Observe a cancelled same-path read and duplicate an already rejected synthetic operation."""

from hashlib import sha256

from batch import require
from preflight_probe_controls import replace_one
import replay
from scripts.build.common import digest
from supplement_018_guards import BROWSER, inputs
from supplement_018_reconcile_denial import BUNDLE, FIXTURES

CASE = "guards-rejected-repeat"
COMMAND = replay.paired.CASES["delivery-retry-updated"]
CHECKS = [
    "INT063.click",
    "W17-075",
    "W17-164",
    "FE11.delivery.serial",
    "INT063.repeat",
    "FE3.account.scope",
    "FE11.delivery.native",
]

# Install the original click observer before the unrelated, cancelled H086.
# Only the request carrying our private marker can be aborted by this route.
BEFORE = """
  const target = selected + '/control'
  const sequence = await send.evaluateHandle(observePreflight, selected)
  let held
  const abort = route => {
    const req = route.request()
    if (req.method() !== 'GET' || req.headers()['x-rc-guard'] !== 'cancel') return route.fallback()
    assert.ok(!held)
    held = req
    return route.abort('aborted')
  }
  await page.route(target, abort)
  const failed = page.waitForEvent('requestfailed', req => req === held)
  const cancelled = await page.evaluate(url =>
    fetch(url, { method: 'GET', headers: {'x-rc-guard': 'cancel'} }).then(() => false, () => true), target)
  await failed
  await page.unroute(target, abort)
  assert.ok(cancelled && held && held.url() === target && await held.response() === null)
  assert.deepEqual(await sequence.jsonValue(), [])
"""
AFTER = """
  assert.deepEqual(await sequence.jsonValue(), ['read', 200, 'send'])
  await sequence.dispose()
  check('INT063.click', !writes.length, '点击前同址独立读取取消，点击后 H086 200，H096 仍未放行')
"""
REPEAT = """
let duplicate
export async function repeatRejected(page, original) {
  assert.equal(armed, undefined)
  assert.equal(original.url, selected + '/messages')
  assert.equal(original.data.operationId, prior)
  duplicate = original
  armed = 'repeat-rejected'
  const response = page.waitForResponse(r => r.url() === original.url && r.request().method() === 'POST')
  await page.evaluate(async ({url, device, data}) => {
    await fetch(url, {
      method: 'POST', headers: {'Content-Type': 'application/json', 'X-RC-Device': device},
      body: JSON.stringify(data),
    })
  }, original)
  const again = await response
  const result = await again.json()
  check('INT063.repeat', !armed && again.status() === 200 &&
    matches(result, prior, 'message', 'rejected'), '同设备同号重复已拒绝操作仍为 HTTP 200 与 rejected')
}
"""
PERMIT = """
  if (armed === 'repeat-rejected') {
    if (!duplicate || req.headers()['x-rc-device'] !== duplicate.device) return false
    assert.deepEqual(body, duplicate.data)
    armed = undefined
    return true
  }
"""


def prepare(src, scenarios, group):
    require(group in ("B", "D") and scenarios == ["clients", CASE], "Wrong 018 scope")
    folder = src / "scripts/frontend_acceptance"
    require(
        sha256(b"".join((folder / name).read_bytes() for name in FIXTURES)).hexdigest() == BUNDLE,
        "Changed FE11 controls",
    )
    page = src / "frontend/tests/browser-receipts.mjs"
    require(digest(page) == inputs()[2][BROWSER], "Wrong click observer")
    original = page.read_text()
    observer = original[
        original.index("function observePreflight(") : original.index("async function sendRace(")
    ]
    retry = folder / "delivery_retry_pair.mjs"
    logic = retry.read_text()
    for anchor, addition in (
        ("  const body = req.postDataJSON()", PERMIT),
        ("  await input.fill(firstText)", BEFORE),
        ("  await page.waitForFunction(() => window.retry.started)", AFTER),
    ):
        logic = replace_one(logic, anchor, anchor + addition)
    retry.write_text(logic + "\n" + observer + REPEAT)
    driver = folder / "fe11_delivery_pair.mjs"
    # Keep the original one-POST limit, serial preflight and native ID list intact.
    # The only extra POST is an exact duplicate after W17-164 has passed.
    anchor = "  await writeFile(evidence, digest, { flag: 'wx', mode: 0o600 })"
    driver.write_text(
        replace_one(
            driver.read_text(),
            anchor,
            anchor
            + """
  const { repeatRejected } = await import('./delivery_retry_pair.mjs')
  await repeatRejected(page, sent[0])
  assert.equal(sent.length, 2)
  assert.deepEqual(sent[1].data, sent[0].data)
""",
        )
    )


def assess(row, report):
    if row["case"] == "clients":
        return True
    return (
        row["case"] == CASE
        and row["checks"] == CHECKS
        and report.get("backend") == ("python" if row["group"] == "B" else "rust")
    )


if __name__ == "__main__":
    cli = replay.parser(__doc__)
    cli.add_argument("--groups", choices=list("BD"), nargs="+", default=list("BD"))
    cli.add_argument("--views", choices=["desktop", "touch"], nargs="+", default=["desktop", "touch"])
    cli.set_defaults(engines=["chromium"], cases=[CASE])
    args = cli.parse_args()
    require(digest(args.pins) == digest(replay.ROOT / "integration/batches/018.json"), "Wrong 018 baseline")
    raise SystemExit(replay.run(args, prepare_extra=prepare, cases={CASE: COMMAND}, assess=assess))
