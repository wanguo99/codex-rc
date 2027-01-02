"""F21-035. Paste a synthetic draft in headless Chromium and save only a personal prompt."""

import asyncio
from hashlib import sha256
import json
import os
from pathlib import Path
import socket
import tempfile

import httpx

from rust_contract import validate
from rust_diff import check, db_snapshot
from rust_fixture import ENROLL, success
from test_rust_admission import Target
from test_rust_plan_browser import PlanHost
from test_rust_workspace_frames import main, profile


DRIVER = r"""
const assert = require('node:assert/strict')
const { createHash } = require('node:crypto')
const { json } = require('node:stream/consumers')
const { chromium } = require('playwright')

let stage = 'launch'
async function exercise() {
  const { origin, digest, password } = await json(process.stdin)
  const { host, port } = new URL(origin)
  assert.match(origin, /^https:\/\/127\.0\.0\.1:\d+$/)
  assert.ok(Number(port) > 1023 && !['7002', '8001'].includes(port))
  const browser = await chromium.launch({
    args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'],
  })
  try {
    const ctx = await browser.newContext({ ignoreHTTPSErrors: true, serviceWorkers: 'block' })
    // An isolated headless process, no system display or inherited user profile.
    await ctx.grantPermissions(['clipboard-write'], { origin })
    const writes = [], blocked = [], receipts = []
    const api = origin + '/api/v2/'
    const endpoint = api + 'prompts'
    let device
    await ctx.route('**/*', route => {
      const r = route.request(), url = r.url(), method = r.method()
      if (new URL(url).origin === origin) {
        if (url === endpoint) {
          const id = r.headers()['x-rc-device']
          if (!id || (device && device !== id)) blocked.push('wrong device')
          device ??= id
          if (method === 'PUT' && !writes.length) {
            writes.push(r.postDataJSON())
            return route.continue()
          }
        }
        if (method === 'GET') return route.continue()
        if (method === 'POST' && url === api + 'auth/login') return route.continue()
      }
      blocked.push('unexpected ' + method)
      return route.abort()
    })
    await ctx.routeWebSocket(dest => dest.href !== 'wss://' + host + '/api/v2/events', ws => {
      blocked.push('unexpected socket')
      return ws.close()
    })
    const page = await ctx.newPage()
    page.setDefaultTimeout(12000)
    page.on('pageerror', () => blocked.push('page error'))
    const button = (root, name) => root.getByRole('button', { name, exact: true })
    const prompt = page.getByRole('dialog', { name: '常用提示词', exact: true })
    const add = button(prompt, '添加')
    const editor = prompt.getByLabel('新的常用提示词')
    const draft = page.getByLabel('会话消息输入', { exact: true })
    const text = '🟦'.repeat(1998) + '汉字'
    const padded = '\u3000 ' + text + ' \u3000'
    assert.equal([...text].length, 2000)

    async function exchange(method, expected, action) {
      const [request] = await Promise.all([
        page.waitForEvent('requestfinished', {
          predicate: r => r.url() === endpoint && r.method() === method,
        }), action(),
      ])
      const response = await request.response()
      assert.equal(response.status(), 200)
      assert.equal(response.headers()['x-rc-stub'], undefined)
      const body = await response.text()
      assert.deepEqual(JSON.parse(body), expected)
      receipts.push({ method, body, status: response.status() })
    }

    async function paste(field, value) {
      await field.focus()
      await field.press('Control+a')
      await page.evaluate(text => navigator.clipboard.writeText(text), value)
      await field.press('Control+v')
      assert.equal(await field.inputValue(), value)
    }

    async function open(revision) {
      const expected = { revision, items: revision ? [text] : [] }
      await exchange('GET', expected, () => button(page, '常用提示词').click())
      await prompt.getByText(/点击直接发送.*账号同步/).waitFor()
      await prompt.locator('.template-add:enabled').click()
      await editor.waitFor()
    }

    async function close(original) {
      await button(prompt, '关闭常用提示词').click()
      await prompt.waitFor({ state: 'detached' })
      assert.equal(await draft.inputValue(), original)
      assert.deepEqual(blocked, [])
    }

    stage = 'login'
    const home = await page.goto(origin + '/login')
    assert.equal(home.status(), 200)
    assert.equal(createHash('sha256').update(await home.body()).digest('hex'), digest)
    await page.fill('#login-name', 'admin')
    await page.fill('#login-password', password)
    await exchange('GET', { revision: 0, items: [] }, () => button(page, '登录').click())
    stage = 'active thread'
    await page.locator('.thread-row').filter({ hasText: 'Plan fixture 0' }).first().click()
    await draft.waitFor()
    await page.waitForLoadState('networkidle')
    await page.evaluate(() => {
      window.pasteEvents = []
      document.addEventListener('paste', e => {
        window.pasteEvents.push([e.isTrusted, e.target.tagName])
      }, true)
    })
    stage = 'over-limit draft'
    const long = text + '界'
    await paste(draft, long)
    await open(0)
    await prompt.getByText('当前草稿超过 2000 字，请编辑常用提示词。', { exact: true }).waitFor()
    assert.equal(await editor.inputValue(), '')
    assert.ok(await add.isDisabled())
    await paste(editor, long)
    assert.ok(await add.isDisabled())
    await close(long)
    assert.equal(writes.length, 0)
    stage = 'prefill and commit'
    await paste(draft, padded)
    await open(0)
    assert.equal(await editor.inputValue(), text)
    assert.ok(await add.isEnabled())
    await paste(editor, padded)
    assert.ok(await add.isEnabled())
    await exchange('PUT', { revision: 1, items: [text] }, () => add.click())
    await prompt.getByText('已添加。', { exact: true }).waitFor()
    await close(padded)
    stage = 'duplicate'
    await open(1)
    assert.equal(await editor.inputValue(), text)
    await add.click()
    await prompt.getByText('该提示词已存在。', { exact: true }).waitFor()
    await close(padded)
    assert.deepEqual(writes, [{ revision: 0, items: [text] }])
    assert.deepEqual(await page.evaluate(() => window.pasteEvents), Array(4).fill([true, 'TEXTAREA']))
    process.stdout.write(JSON.stringify(receipts))
  } finally {
    await browser.close()
  }
}
exercise().catch(error => {
  const line = error.stack?.match(/\[eval\]:(\d+):\d+/)?.[1]
  process.stdout.write(stage + ' (' + error.name + ' line ' + line + ')')
  process.exitCode = 1
})
"""


async def exercise(root, binary, dist, port):
    check(port not in (7002, 8001), "reserved port")
    async with PlanHost(root).listen() as host, profile(root, binary, dist, port) as setup:
        actor, password, url, _, db = setup
        link = success(await actor.post(ENROLL, json=host.enrollment(False)))
        target = Target(actor, host, None, link)
        check(success(await target.resume(0, target.body()))["state"] == "confirmed", "attach")
        before = db_snapshot(db)["operations"]
        params = dict(
            origin=url, password=password, digest=sha256((dist / "index.html").read_bytes()).hexdigest()
        )
        proc = await asyncio.create_subprocess_exec(
            "node",
            "-e",
            DRIVER,
            cwd=dist.parent,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        try:
            output, _ = await asyncio.wait_for(proc.communicate(json.dumps(params).encode()), 90)
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
        if proc.returncode:
            raise AssertionError(("Chromium paste", output.decode()[:80]))
        receipts = json.loads(output)
        check([r["method"] for r in receipts] == ["GET", "GET", "GET", "PUT", "GET"], "prompt requests")
        for row in receipts:
            request = httpx.Request(row["method"], url + "/api/v2/prompts")
            validate(httpx.Response(row["status"], content=row["body"], request=request))
        check(
            success(await actor.get("prompts")) == {"revision": 1, "items": ["🟦" * 1998 + "汉字"]},
            "independent device readback",
        )
        check(
            db_snapshot(db)["operations"] == before
            and not host.calls("turn/start")
            and not host.calls("turn/steer")
            and not host.responses,
            "cannot dispatch from add",
        )


if __name__ == "__main__":
    scratch = Path(os.environ["TMPDIR"]).resolve(strict=True)
    check(
        __debug__
        and os.geteuid() != 0
        and not scratch.is_relative_to("/tmp")
        and {name for _, name in socket.if_nameindex()} == {"lo"}
        and not ({"DISPLAY", "WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS"} & os.environ.keys()),
        "isolated headless loopback namespace and private TMPDIR required",
    )
    tempfile.tempdir = str(scratch)
    main(__doc__, {"paste": exercise})
