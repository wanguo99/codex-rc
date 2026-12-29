"""F21-034/040. Two real devices, a stale prompt edit and a late previous-account read."""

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
from test_rust_prompt_browser import USER
from test_rust_prompts import error
from test_rust_roles import create
from test_rust_workspace_frames import main, profile

DRIVER = r"""
const assert = require('node:assert/strict')
const { createHash } = require('node:crypto')
const { json } = require('node:stream/consumers')
const { chromium } = require('playwright')
let stage = 'setup'
async function exercise() {
  const { origin, digest, user, password, admin, initial, latest, other } = await json(process.stdin)
  assert.match(origin, /^https:\/\/127\.0\.0\.1:\d+$/)
  const endpoint = origin + '/api/v2/prompts'
  const sessions = new Set(), blocked = [], replies = [], writes = []
  const browser = await chromium.launch({
    args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'],
  })
  const panel = p => p.getByRole('dialog', { name: '常用提示词', exact: true })
  const button = (p, name) => p.getByRole('button', { name, exact: true })
  const list = p => panel(p).locator('.template-choice')
  async function request(page, method, expected) {
    const req = await page.waitForEvent('requestfinished', {
      predicate: r => r.url() === endpoint && r.method() === method,
    })
    const response = await req.response()
    assert.equal(req.failure(), null)
    assert.equal(response.headers()['x-rc-stub'], undefined)
    assert.equal(response.status(), expected ? 200 : 409)
    const body = await response.text()
    if (expected) assert.deepEqual(JSON.parse(body), expected)
    else assert.equal(JSON.parse(body).code, 'HTTP_409')
    replies.push({ method, status: response.status(), body })
    return req.headers()['x-rc-device']
  }
  async function device() {
    const ctx = await browser.newContext({ ignoreHTTPSErrors: true, serviceWorkers: 'block' })
    await ctx.route('**/*', route => {
      const req = route.request()
      if (new URL(req.url()).origin === origin) {
        if (req.method() === 'GET') return route.continue()
        if (req.method() === 'POST' && ['login', 'logout'].some(x => req.url() === origin + '/api/v2/auth/' + x))
          return route.continue()
        if (req.method() === 'PUT' && req.url() === endpoint) {
          writes.push([req.headers()['x-rc-device'], req.postDataJSON()])
          return route.continue()
        }
      }
      blocked.push('network request')
      return route.abort()
    })
    await ctx.routeWebSocket(u => u.href !== origin.replace('https:', 'wss:') + '/api/v2/events', socket => {
      blocked.push('socket')
      return socket.close()
    })
    const p = await ctx.newPage()
    p.setDefaultTimeout(10000)
    p.on('pageerror', () => blocked.push('page error'))
    const response = await p.goto(origin + '/login')
    assert.equal(response.status(), 200)
    assert.equal(createHash('sha256').update(await response.body()).digest('hex'), digest)
    return p
  }
  async function enter(page, name, secret, expected) {
    await page.getByLabel('用户名', {exact: true}).fill(name)
    await page.getByLabel('密码', {exact: true}).fill(secret)
    const [id] = await Promise.all([request(page, 'GET', expected), button(page, '登录').click()])
    assert.ok(id && !sessions.has(id))
    sessions.add(id)
    await page.getByText('暂无连接可用，请前往连接管理配置。', {exact: true}).waitFor()
    await page.waitForLoadState('networkidle')
    const [opened] = await Promise.all([request(page, 'GET', expected), button(page, '常用提示词').click()])
    assert.equal(opened, id)
    await panel(page).getByText(expected.items[0], {exact: true}).waitFor()
    assert.deepEqual(await list(page).allTextContents(), expected.items)
    return id
  }
  async function close(page) {
    await button(panel(page), '关闭常用提示词').click()
    await panel(page).waitFor({state: 'detached'})
  }
  try {
    stage = 'two devices at revision one'
    const a = await device(), b = await device()
    const first = await enter(a, user, password, initial)
    const second = await enter(b, user, password, initial)
    stage = 'second device removes first item'
    const [saved] = await Promise.all([request(b, 'PUT', latest), panel(b).locator('.template-remove').first().click()])
    assert.equal(saved, second)
    await panel(b).getByText(initial.items[0], {exact: true}).waitFor({state: 'detached'})
    assert.deepEqual(await list(b).allTextContents(), latest.items)
    stage = 'stale clear, no automatic retry'
    await a.bringToFront()
    assert.deepEqual(await list(a).allTextContents(), initial.items)
    const [failed, reread] = await Promise.all([
      request(a, 'PUT', null), request(a, 'GET', latest), button(panel(a), '清空常用提示词').click(),
    ])
    assert.equal(failed, first)
    assert.equal(reread, first)
    await panel(a).getByRole('alert').getByText('重新读取', {exact: true}).waitFor()
    assert.match(await panel(a).getByRole('alert').innerText(), /提示词已更新，请核对列表后重新保存。/)
    assert.deepEqual(await list(a).allTextContents(), latest.items)
    stage = 'hold a completed read while the account changes'
    // Delay delivery of the already-parsed real payload. Do not synthesize
    // a response or prevent the application from aborting its own reader.
    await a.evaluate(url => {
      const read = Response.prototype.json
      Response.prototype.json = async function(...args) {
        const result = await read.apply(this, args)
        if (this.url === url) {
          Response.prototype.json = read
          await new Promise(resolve => { window.releasePrompt = resolve })
        }
        return result
      }
    }, endpoint)
    const [held] = await Promise.all([request(a, 'GET', latest), button(panel(a), '重新读取').click()])
    assert.equal(held, first)
    await a.waitForFunction(() => typeof window.releasePrompt === 'function')
    await close(a)
    await a.getByRole('button', { name: /用户账户菜单$/ }).click()
    await a.getByRole('menuitem', { name: '退出登录', exact: true }).click()
    await a.getByRole('heading', {name: '登录工作台'}).waitFor()
    stage = 'different subject in the same document'
    await enter(a, 'admin', admin, other)
    await a.evaluate(async () => {
      window.releasePrompt()
      delete window.releasePrompt
      await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))
    })
    assert.deepEqual(await list(a).allTextContents(), other.items)
    assert.equal(await panel(a).getByRole('alert').count(), 0)
    assert.equal(sessions.size, 3)
    assert.deepEqual(writes, [[second, {revision: 1, items: latest.items}], [first, {revision: 1, items: []}]])
    assert.deepEqual(blocked, [])
    process.stdout.write(JSON.stringify(replies))
  } finally {
    await browser.close()
  }
}
exercise().catch(e => {
  const line = e.stack?.match(/\[eval\]:(\d+):\d+/)?.[1]
  process.stdout.write(stage + ' (' + e.name + ' line ' + line + ')')
  process.exitCode = 1
})
"""


async def races(root, binary, dist, port):
    check(port not in (7002, 8001), "reserved port")
    async with profile(root, binary, dist, port) as (admin, secret, url, state, db):
        _, password = await create(admin, url, state, USER)
        async with login(url, state, password, USER) as owner:
            initial = {"revision": 1, "items": ["首项", "保留项"]}
            other = {"revision": 1, "items": ["独立收藏"]}
            latest = {"revision": 2, "items": initial["items"][1:]}
            for client, prompts in ((admin, other), (owner, initial)):
                reply = await client.put("prompts", json={**prompts, "revision": 0})
                check(success(reply) == prompts, "initial library")
            params = dict(
                origin=url,
                digest=sha256((dist / "index.html").read_bytes()).hexdigest(),
                user=USER,
                password=password,
                admin=secret,
                initial=initial,
                latest=latest,
                other=other,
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
                output, _ = await asyncio.wait_for(proc.communicate(json.dumps(params).encode()), 75)
            finally:
                if proc.returncode is None:
                    proc.kill()
                    await proc.wait()
            if proc.returncode:
                raise AssertionError(("Chromium prompt races", output.decode()[:96]))
            rows = json.loads(output)
            check(len(rows) == 10, "expected all ten browser observations")
            check([r["status"] for r in rows if r["method"] == "PUT"] == [200, 409], "write receipts")
            for row in rows:
                request = httpx.Request(row["method"], url + "/api/v2/prompts")
                response = httpx.Response(row["status"], content=row["body"], request=request)
                if response.is_error:
                    check(error(response) == (409, "HTTP_409"), "conflict model")
                else:
                    validate(response)
            for client, expected in ((admin, other), (owner, latest)):
                check(success(await client.get("prompts")) == expected, "library after identity change")
                check(success(await client.get("targets"))["items"] == [], "no target")
            check(db_snapshot(db)["operations"] == 0, "no native operations")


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
    main(__doc__, {"races": races})
