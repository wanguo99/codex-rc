"""F21-034/035, 037–040. Personal prompts in an empty stock Chromium workbench."""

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
from rust_fixture import login, success
from test_rust_roles import create
from test_rust_workspace_frames import main, profile

USER = "fixture-prompts"
CHROMIUM = r"""
const assert = require('node:assert/strict')
const { createHash } = require('node:crypto')
const { json } = require('node:stream/consumers')
const { chromium } = require('playwright')
let stage = 'startup'

async function run() {
  const { origin, digest, username, password, admin } = await json(process.stdin)
  const { host, port } = new URL(origin)
  assert.match(origin, /^https:\/\/127\.0\.0\.1:\d+$/)
  assert.ok(Number(port) > 1023 && !['7002', '8001'].includes(port))
  const endpoint = origin + '/api/v2/prompts'
  const browser = await chromium.launch({
    args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'],
  })
  const blocked = [], receipts = [], writes = [], devices = new Set()
  let loseNext = false, lost, gate
  const model = (revision, items) => ({ revision, items })
  const button = (root, name) => root.getByRole('button', { name, exact: true })
  const panel = page => page.getByRole('dialog', { name: '常用提示词', exact: true })
  const choices = page => panel(page).locator('.template-choice')
  // An identity change can cancel an in-flight refresh after headers arrive.
  // Wait for a completed request, including the full body, with the page timeout.
  const wait = (page, method) => page.waitForEvent('requestfinished', {
    predicate: req => req.url() === endpoint && req.method() === method,
  }).then(req => req.response())

  async function receipt(response, method, expected) {
    assert.equal(response.status(), 200)
    assert.equal(response.headers()['x-rc-stub'], undefined)
    if (response.request) assert.equal(response.request().failure(), null)
    const body = await response.text()
    assert.deepEqual(JSON.parse(body), expected)
    receipts.push({ method, status: response.status(), body })
  }

  async function session(name, secret, expected) {
    stage = 'isolated browser login ' + (devices.size + 1)
    const ctx = await browser.newContext({ ignoreHTTPSErrors: true, serviceWorkers: 'block' })
    let device, logins = 0
    await ctx.route('**/*', async route => {
      const req = route.request()
      const method = req.method(), url = req.url()
      if (new URL(url).origin === origin) {
        if (url === endpoint) {
          const id = req.headers()['x-rc-device']
          if (!id || (device && id !== device)) blocked.push('wrong device')
          device ??= id
          if (method === 'PUT' && name === username) {
            writes.push(req.postDataJSON())
            if (gate) await gate
            if (loseNext) {
              loseNext = false
              // Deliver the original request once. Only its reply is lost.
              lost = await route.fetch({ maxRedirects: 0, maxRetries: 0 })
              return route.abort('failed')
            }
            return route.continue()
          }
        }
        if (method === 'GET') return route.continue()
        if (method === 'POST' && url === origin + '/api/v2/auth/login' && ++logins === 1)
          return route.continue()
      }
      blocked.push('unexpected network request')
      return route.abort()
    })
    await ctx.routeWebSocket(dest => dest.href !== 'wss://' + host + '/api/v2/events', socket => {
      blocked.push('unexpected socket')
      return socket.close()
    })
    ctx.on('response', r => {
      if (r.url() === endpoint && (r.status() !== 200 || 'x-rc-stub' in r.headers()))
        blocked.push('invalid prompt response')
    })
    ctx.on('page', page => {
      page.on('pageerror', () => blocked.push('page error'))
      page.setDefaultTimeout(10000)
    })
    const page = await ctx.newPage()
    const home = await page.goto(origin + '/login')
    assert.equal(home.status(), 200)
    assert.equal(createHash('sha256').update(await home.body()).digest('hex'), digest)
    await page.getByLabel('用户名', {exact: true}).fill(name)
    await page.getByLabel('密码', {exact: true}).fill(secret)
    const [read] = await Promise.all([wait(page, 'GET'), button(page, '登录').click()])
    await receipt(read, 'GET', expected)
    assert.equal(logins, 1)
    assert.ok(device && !devices.has(device))
    devices.add(device)
    await page.getByText('暂无连接可用，请前往连接管理配置。', {exact: true}).waitFor()
    assert.equal(await page.locator('.thread-entry').count(), 0)
    return page
  }

  async function visible(page, items) {
    await panel(page).locator('.template-add:enabled').waitFor()
    await page.waitForFunction(expected => {
      const el = document.querySelector('.template-dialog')
      const texts = [...el.querySelectorAll('.template-choice')].map(n => n.textContent.trim())
      return JSON.stringify(texts) === JSON.stringify(expected)
        && el.querySelectorAll('.template-remove:enabled').length === expected.length
    }, items)
    assert.deepEqual(await choices(page).allTextContents(), items)
    assert.equal(await panel(page).locator('[role=alert]').count(), 0)
    assert.equal(await panel(page).locator('.template-empty').count(), items.length ? 0 : 1)
    assert.deepEqual(blocked, [])
  }

  async function open(page, expected) {
    await page.waitForLoadState('networkidle')
    const [read] = await Promise.all([wait(page, 'GET'), button(page, '常用提示词').click()])
    await receipt(read, 'GET', expected)
    await panel(page).getByText(/管理常用提示词.*账号同步/).waitFor()
    await visible(page, expected.items)
  }

  async function reopen(page, expected) {
    await button(panel(page), '关闭常用提示词').click()
    await panel(page).waitFor({state: 'detached'})
    await open(page, expected)
  }

  async function change(page, revision, next, action, drop = false) {
    assert.equal(writes.length, revision)
    const after = model(revision + 1, next)
    loseNext = drop
    const [response] = await Promise.all([wait(page, drop ? 'GET' : 'PUT'), action()])
    if (drop) {
      assert.ok(lost && !loseNext)
      await receipt(lost, 'PUT', after)
      await lost.dispose()
    }
    await receipt(response, drop ? 'GET' : 'PUT', after)
    await visible(page, next)
    assert.equal(writes.length, revision + 1)
    assert.deepEqual(writes[revision], model(revision, next))
  }

  try {
    const empty = model(0, [])
    const page = await session(username, password, empty)
    stage = 'open empty library'
    await open(page, empty)
    const dialog = panel(page), choicesHere = choices(page)
    const editor = dialog.getByLabel('新的常用提示词')
    const add = button(dialog, '添加')
    const items = ['第一条 🟦', '第二条', '第三条']
    for (const [i, text] of items.entries()) {
      stage = 'add trimmed prompt ' + i
      await dialog.locator('.template-add').click()
      if (!i) {
        await editor.fill(' \u3000\n')
        assert.ok(await add.isDisabled())
        await editor.fill('🟦'.repeat(2001))
        assert.ok(await add.isDisabled())
        await editor.fill('🟦'.repeat(2000))
        assert.ok(await add.isEnabled())
      }
      await editor.fill('\u3000 ' + text + '\n')
      await change(page, i, items.slice(0, i + 1), () => add.click())
    }
    stage = 'reject duplicate without writing'
    await dialog.locator('.template-add').click()
    await editor.fill(' ' + items[0] + ' ')
    await add.click()
    await dialog.getByText('该提示词已存在。', {exact: true}).waitFor()
    await visible(page, items)
    assert.equal(writes.length, 3)

    stage = 'return a drag to its original slot'
    const first = await choicesHere.first().boundingBox()
    const last = await choicesHere.last().boundingBox()
    const ghost = page.locator('.drag-preview')
    async function drag() {
      await page.mouse.move(first.x + 10, first.y + 10)
      await page.mouse.down()
      await page.mouse.move(last.x + 10, last.y + 10, {steps: 6})
      assert.ok((await ghost.textContent()).includes(items[0]))
      assert.ok(Math.abs((await ghost.boundingBox()).y - last.y) < 6)
      assert.ok((await page.locator('[data-drag-slot]').boundingBox()).y > first.y)
    }
    await drag()
    await page.mouse.move(first.x + 10, first.y + 10, {steps: 6})
    await page.mouse.up()
    await visible(page, items)
    assert.equal(writes.length, 3)
    stage = 'drag first to last'
    await drag()
    const dragged = [items[1], items[2], items[0]]
    await change(page, 3, dragged, () => page.mouse.up())
    assert.equal(await ghost.count(), 0)
    await reopen(page, model(4, dragged))

    stage = 'keyboard reorder and verify lost receipt'
    const ordered = [items[1], items[0], items[2]]
    await change(page, 4, ordered, () => choicesHere.last().press('ArrowUp'), true)
    await reopen(page, model(5, ordered))
    stage = 'single removal'
    const remaining = ordered.slice(0, 2)
    // Hold the removal PUT before forwarding it. Until confirmation
    // the old list must remain visible and a competing clear must be disabled.
    let release
    gate = new Promise(resolve => { release = resolve })
    await change(page, 5, remaining, async () => {
      try {
        await Promise.all([
          page.waitForRequest(r => r.url() === endpoint && r.method() === 'PUT'),
          dialog.locator('.template-remove').last().click(),
        ])
        await dialog.locator('.template-remove:disabled').last().waitFor()
        assert.deepEqual(await choicesHere.allTextContents(), ordered)
        assert.ok(await button(dialog, '清空常用提示词').isDisabled())
        assert.ok(await dialog.locator('.template-add').isDisabled())
      } finally {
        release()
        gate = undefined
      }
    })
    await reopen(page, model(6, remaining))

    const foreign = await session('admin', admin, empty)
    stage = 'separate account'
    await open(foreign, empty)
    const peer = await session(username, password, model(6, remaining))
    stage = 'second device order'
    await open(peer, model(6, remaining))
    stage = 'clear library'
    await page.bringToFront()
    await change(page, 6, [], () => button(dialog, '清空常用提示词').click())
    await dialog.locator('.template-add:focus').waitFor()
    await reopen(page, model(7, []))
    stage = 'refresh second device'
    const [read] = await Promise.all([wait(peer, 'GET'), peer.reload()])
    await receipt(read, 'GET', model(7, []))
    await open(peer, model(7, []))
    assert.equal(devices.size, 3)
    assert.equal(writes.length, 7)
    assert.deepEqual(blocked, [])
  } finally {
    await browser.close()
  }
  process.stdout.write(JSON.stringify(receipts))
}
run().catch(error => {
  // Don't print response bodies, DOM fragments, login details or local paths.
  const location = error.stack?.match(/\[eval\]:(\d+):\d+/)?.[1]
  const kind = error.name === 'AssertionError' ? 'assertion' : error.name === 'TimeoutError' ? 'timeout'
    : error.message.includes('Network.getResponseBody') ? 'CDP body'
    : error.message.includes('response.text') ? 'reading body'
    : error.message.includes('aborted') || error.message.includes('ERR_ABORTED') ? 'aborted' : 'error'
  process.stdout.write(stage + ' (' + kind + ', JS line ' + location + ')')
  process.exitCode = 1
})
"""


async def browser(dist, url, password, admin):
    params = dict(
        origin=url,
        digest=sha256((dist / "index.html").read_bytes()).hexdigest(),
        username=USER,
        password=password,
        admin=admin,
    )
    proc = await asyncio.create_subprocess_exec(
        "node",
        "-e",
        CHROMIUM,
        cwd=dist.parent,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        output, _ = await asyncio.wait_for(proc.communicate(json.dumps(params).encode()), 100)
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
    if proc.returncode:
        raise AssertionError(("Chromium prompt library", output.decode()[:80]))
    receipts = json.loads(output)
    check(len(receipts) == 20, "expected all browser prompt responses")
    for row in receipts:
        request = httpx.Request(row["method"], url + "/api/v2/prompts")
        validate(httpx.Response(row["status"], content=row["body"], request=request))
    check(sum(row["method"] == "PUT" for row in receipts) == 7, "exact browser write count")
    print("Chromium prompt library verified", len(receipts), "HTTP responses")


async def prompts(root, binary, dist, port):
    check(port not in (7002, 8001), "reserved port")
    async with profile(root, binary, dist, port) as (admin, admin_password, url, state, central):
        _, password = await create(admin, url, state, USER)
        async with login(url, state, password, USER) as owner:
            for client in (owner, admin):
                check(success(await client.get("targets"))["items"] == [], "empty workbench")
                check(success(await client.get("prompts")) == {"revision": 0, "items": []}, "new library")
            await browser(dist, url, password, admin_password)
            for client, revision in ((owner, 7), (admin, 0)):
                check(success(await client.get("targets"))["items"] == [], "no SSH enrollment")
                check(
                    success(await client.get("prompts")) == {"revision": revision, "items": []},
                    "final library",
                )
            check(db_snapshot(central)["operations"] == 0, "no native operations")


if __name__ == "__main__":
    scratch = Path(os.environ["TMPDIR"]).resolve(strict=True)
    check(
        __debug__
        and os.geteuid() != 0
        and not scratch.is_relative_to("/tmp")
        and {name for _, name in socket.if_nameindex()} == {"lo"},
        "use an isolated, unprivileged loopback namespace with private TMPDIR",
    )
    tempfile.tempdir = str(scratch)
    main(__doc__, {"prompts": prompts})
