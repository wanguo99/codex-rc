"""INT-030. Observe genuine 15s expiry and an independent pre-dispatch network failure."""

from batch import require
import replay
from receipt_guard_probe import once
from scripts.build.common import digest

FIXTURES = {
    "invitations": ("invitation_pair", "af45105a193ec0fc2e38d2bf62d0be59bf52df37f01a7ffd63c478b53363ca38"),
    "recovery": ("issued_recovery_pair", "3459a1aac60e5fb20b3d89ad3975609d12c8df9451b59412a649ea1c11fa34d8"),
}
# Do not synthesize a TimeoutError or move the form's actual deadline.
EXPIRE = """
  const started = performance.now()
  await page.evaluate(url => {
    const fetch = window.fetch
    window.fetch = async function(path, options) {
      if (new URL(path, location.href).href !== url || options?.method !== 'POST')
        return fetch.call(this, path, options)
      window.fetch = fetch
      const response = await fetch.call(this, path, options)
      window.__heldStatus = response.status
      const signal = options.signal
      if (!signal.aborted) await new Promise(resolve => signal.addEventListener('abort',resolve,{once:true}))
      window.__elapsed = signal.reason?.name === 'TimeoutError'
      signal.throwIfAborted()
    }
  }, consume)
  await SEND()
  await page.waitForFunction(() => window.__elapsed, null, {timeout:20000})
  const status = await page.evaluate(() => window.__heldStatus)
  assert.ok(performance.now() - started >= 15000)
"""
FAULT = """
  let attempts = 0
  await page.route(consume, async route => {
    assert.equal(route.request().method(), 'POST')
    attempts++
    await route.abort('connectionfailed')
  }, {times:1})
  await SEND()
"""
NOTICE = """
  const alert = page.getByRole('alert').filter({hasText:/超时|异常|失败|网络/})
  await alert.waitFor()
  const text = (await alert.innerText()).trim()
  const message = /^(请求超时，结果待核对)。?$/.test(text) ? 'approved' :
                  /^等待超时，请核对操作结果。?$/.test(text) ? 'former' :
                  text.includes('网络') ? 'network' : 'other'
  check('INT.account.MODE.' + message, true, '记录实际告警类别，依据附加判据裁决')
"""
RETRY = """
  assert.equal(attempts, 1)
  assert.equal(writes.length, 0)
  assert.equal(await field(page,'新密码').inputValue(),'')
  assert.equal(await field(page,'确认新密码').inputValue(),'')
  assert.ok(await BUTTON.isEnabled())
  check('INT.account.retry', true, '仅本次未到服务，清空密码，用户重新填写后才主动重试')
  await fillNew(page, NEXT)
"""


CURRENT = {
    "invitations": "1bdeb3bdcf9ba922186ac9cb1a32db5e5c7c87aa3a0b97445cedea1f97b06206",
    "recovery": "3b2b611e5b3985ac39d08a186a45798821e0edb857fb8bd408f06d68233a067c",
}


def inject(text, invite, mode):
    require(mode in ("deadline", "network"), "Unknown failure mode")
    send = "send" if invite else "post"
    kind = "expire" if invite else "timeout"
    text = once(
        text,
        "run(['tap', 'enter', 'expire'], true)" if invite else "run(['tap', 'enter', 'timeout'])",
        "run(['" + kind + "']" + (", false)" if invite else ")"),
    )
    start = "if (kind === '" + kind + "') {"
    end = "await page.getByRole('alert').filter({ hasText: '等待超时，请核对操作结果' }).waitFor()"
    if end not in text:
        end = end.replace("等待超时，请核对操作结果", "请求超时，结果待核对")
    original = text[text.index(start) : text.index(end) + len(end)]
    if mode == "deadline":
        body = start + EXPIRE
    else:
        original = text[
            text.index(start) : text.index("const [reply] = await Promise.all", text.index(start))
        ]
        body = FAULT
    body = body.replace("SEND", send) + NOTICE.replace("MODE", mode)
    if mode == "network":
        body += RETRY.replace("BUTTON", "choose(page)" if invite else "submit").replace(
            "NEXT", "secret()" if invite else "change"
        )
    return once(text, original, body)


def assess(row, report):
    if row["case"] == "clients":
        return True
    total = 2 if row["case"] == "registry-invitations" else 1
    checks = row["checks"]
    labels = [x for x in checks if x.startswith("INT.account.")]
    return (
        labels == ["INT.account.deadline.approved"] * total
        or labels == ["INT.account.network.network", "INT.account.retry"] * total
    )


def main():
    cli = replay.parser(__doc__)
    cli.add_argument("mode", choices=("network", "deadline"))
    cli.add_argument("--groups", nargs="+", choices=list("ABCD"), default=["A", "B"])
    args = cli.parse_args()
    args.engines, args.views = ["chromium"], ["desktop"]
    args.cases = ["registry-" + k for k in FIXTURES]

    def setup(src, scenarios, group):
        for name, (stem, expected) in FIXTURES.items():
            page = src / "scripts/frontend_acceptance" / (stem + ".mjs")
            require(digest(page) in {expected, CURRENT[name]}, "Review changed service fixture")
            page.write_text(inject(page.read_text(), name == "invitations", args.mode))

    return replay.run(args, prepare_extra=setup, assess=assess)


if __name__ == "__main__":
    raise SystemExit(main())
