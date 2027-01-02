"""Record the last completed guard operation even when a child expires before JSON emission."""

from batch import require
from preflight_probe_controls import replace_one
import replay
import supplement_018_guards_live as live
from upload_018 import fixed

FIRST = "5ab1254656e385a940c289ccf9050039ddc1f5f555aff5423feadf2bcfdf8f0d"
STEPS = {
    "open": "  const ctx = await open(page, activate, requireSerial)",
    "observe": "  const sequence = await send.evaluateHandle(observePreflight, selected)",
    "route": "  await page.route(target, abort)",
    "failed": "  await failed",
    "unroute": "  await page.unroute(target, abort)",
    "cancelled": "  assert.deepEqual(await sequence.jsonValue(), [])",
    "click": "  await activate(send)",
    "held": "  await page.waitForFunction(() => window.retry.started)",
    "pending": "  const active = await update(ctx, 'arrive', 1)",
    "released": "  await page.evaluate(() => window.retry.resolve())",
    "rejected": "  const data = await r.json()",
    "retired": "  const retired = await update(ctx, 'retire', 0)",
    "updated": "        await stage(variant)",
    "duplicate": "  armed = 'repeat-rejected'",
    "permitted": "    assert.deepEqual(body, duplicate.data)",
    "received": "  const again = await response",
    "done": "  const result = await again.json()",
}
LOGGER = """
import { appendFileSync as writeGuardStep } from 'node:fs'
function note(label) {
  writeGuardStep(process.env.RC_TRACE_PATH + '.steps', label + '\\n', { mode: 0o600 })
}
"""


def prepare(src, scenarios, group):
    live.prepare(src, scenarios, group)
    retry = src / "scripts/frontend_acceptance/delivery_retry_pair.mjs"
    body = retry.read_text()
    for label, anchor in STEPS.items():
        body = replace_one(body, anchor + "\n", anchor + f"\n  note('{label}')\n")
    retry.write_text(LOGGER + body)


def consume(src, scenarios, group):
    """Read the duplicate acknowledgment on the page. Verify its header and exact request in Playwright."""
    prepare(src, scenarios, group)
    retry = src / "scripts/frontend_acceptance/delivery_retry_pair.mjs"
    body = retry.read_text()
    for before, after in (
        (
            "  await page.evaluate(async ({url, device, data}) => {",
            "  const consumed = await page.evaluate(async ({url, device, data}) => {",
        ),
        (
            "    await fetch(url, {\n      method: 'POST'",
            "    const reply = await fetch(url, {\n      method: 'POST'",
        ),
        ("  }, original)", "    return {status:reply.status, body:await reply.json()}\n  }, original)"),
        (
            "  const result = await again.json()",
            """  assert.equal(consumed.status, again.status())
  assert.deepEqual(again.request().postDataJSON(), original.data)
  const result = consumed.body""",
        ),
    ):
        body = replace_one(body, before, after)
    body = replace_one(
        body, "  const again = await response", "  note('body-read')\n  const again = await response"
    )
    retry.write_text(body)


def read(path):
    require(path.resolve() == path, "Linked steps")
    rows = path.read_text().splitlines()
    require(rows and rows in (list(STEPS)[: len(rows)], CONSUMED[: len(rows)]), "Unexpected diagnostic step")
    return rows


CONSUMED = list(STEPS)
CONSUMED.insert(CONSUMED.index("received"), "body-read")


if __name__ == "__main__":
    cli = replay.parser(__doc__)
    cli.add_argument("--browser-body", action="store_true")
    cli.add_argument("--groups", choices=list("BD"), nargs="+", default=list("BD"))
    cli.add_argument("--views", choices=["desktop", "touch"], nargs="+", default=["desktop", "touch"])
    cli.set_defaults(engines=["chromium"], cases=[live.CASE])
    args = cli.parse_args()
    fixed(args.pins)
    raise SystemExit(
        replay.run(
            args,
            prepare_extra=consume if args.browser_body else prepare,
            cases={live.CASE: live.COMMAND},
            assess=live.assess,
        )
    )
