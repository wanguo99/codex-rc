"""P0-05B. Stock Chromium and direct registration on isolated Python and Rust HTTPS services."""

import argparse
import asyncio
from contextlib import closing
import hmac
import json
import os
from pathlib import Path
import secrets
import sqlite3
import ssl
import tempfile
from unittest.mock import patch

import httpx

from rust_cli import free_port
from rust_contract import async_response, finish
from rust_diff import ROOT, check, private_environment, start_python, start_rust
from rust_fixture import Fixture, login, success
from test_rust_accounts import TICKETS, USERS, rotate
from test_rust_lifecycle import error
from test_rust_tickets import SETTINGS, issue

REGISTER = "auth/register"
SESSION = "auth/session"

# Playwright comes from the stock frontend. Only pass secret values via stdin.
# The browser returns a fixed stage on failure, never a URL, exception or body.
BROWSER = r"""
const assert = require('node:assert/strict')
const {json} = require('node:stream/consumers')
const {chromium} = require('playwright')
let stage = 'start'

async function test(browser, {url, enabled, password, ticket}) {
  const origin = new URL(url)
  assert.ok(origin.origin === url && origin.protocol === 'https:' && origin.hostname === '127.0.0.1')
  assert.ok(Number(origin.port) >= 1024 && origin.port !== '7002')
  const context = await browser.newContext({ignoreHTTPSErrors: true, serviceWorkers: 'block'})
  const register = url + '/api/v2/auth/register'
  const session = url + '/api/v2/auth/session'
  const login = url + '/api/v2/auth/login'
  let blocked = false, writes = 0, logins = 0, sockets = 0
  await context.route('**/*', route => {
    const req = route.request()
    const dest = new URL(req.url())
    if (dest.origin === url && !dest.searchParams.has('code')) {
      if (req.method() === 'GET') return route.continue()
      if (req.method() === 'POST' && req.url() === register && ++writes === 1) return route.continue()
      if (req.method() === 'POST' && req.url() === login && ++logins === 1) return route.continue()
    }
    blocked = true
    return route.abort()
  })
  await context.routeWebSocket(
    dest => dest.href !== 'wss://' + origin.host + '/api/v2/events',
    ws => { blocked = true; return ws.close() },
  )
  const page = await context.newPage()
  page.on('websocket', () => sockets++)
  page.setDefaultTimeout(10000)
  const role = (role, name) => page.getByRole(role, {name, exact: true})
  const field = name => page.getByLabel(name, {exact:true})
  const button = name => role('button',name)
  const link = role('link','注册账号')
  const form = role('heading','注册普通账号')
  const back = async () => {
    await button('返回登录').click()
    await role('heading','登录工作台').waitFor()
    assert.equal(await form.count(),0)
  }
  stage = 'entry'
  await page.goto(url + '/login')
  await role('heading','登录工作台').waitFor()
  if (!enabled) {
    assert.equal(await link.count(),0)
    await page.goto(url + '/?register=1')
    await role('heading','登录工作台').waitFor()
    assert.equal(await link.count() + await form.count() + writes + logins + sockets,0)
    assert.ok(!blocked)
    return
  }
  await link.waitFor()
  assert.equal(await link.getAttribute('href'),'/?register=1')
  await page.fill('#login-name','fixture-seed')
  await link.click()
  await form.waitFor()
  assert.equal(await field('用户名').inputValue(),'fixture-seed')
  assert.equal(await button('忘记密码').count(),0)
  await back()
  stage = 'invitation'
  const fragment = new URLSearchParams({account:'invite',username:ticket.username,code:ticket.code})
  await page.goto(url + '/?register=1#' + fragment)
  await role('heading','接受注册邀请').waitFor()
  assert.equal(await form.count(),0)
  assert.ok(!new URL(page.url()).hash && await field('一次性凭据').inputValue() === ticket.code)
  await back()
  stage = 'deep link'
  await page.goto(url + '/?register=1')
  await form.waitFor()
  assert.ok(!new URL(page.url()).searchParams.has('register'))
  const username = 'fixture-browser'
  await field('用户名').fill(username)
  await field('新密码').fill(password)
  await field('确认新密码').fill(password)
  stage = 'submission'
  const [response] = await Promise.all([page.waitForResponse(register),button('创建账号').click()])
  assert.equal(response.status(),201)
  assert.ok(response.headers()['cache-control'].includes('no-store'))
  const input = response.request().postDataJSON()
  assert.ok(input.username === username && input.password === password && Object.keys(input).length === 2)
  const result = await response.json()
  assert.ok(result.method === 'code' && result.code.length >= 32)
  await page.getByText('账号已创建。请保存这组单次恢复码，它只显示这一次。',{exact:true}).waitFor()
  const recovery = field('恢复码')
  assert.ok(await recovery.inputValue() === result.code && !await recovery.isEditable())
  assert.equal(await recovery.count(),1)
  assert.equal(logins + sockets,0)
  const guest = await (await context.request.get(session,{maxRedirects:0})).json()
  assert.ok(guest.publicRegistration && !guest.authenticated)
  stage = 'return'
  await back()
  assert.equal(await recovery.count(),0)
  assert.equal(await page.locator('#login-name').inputValue(),username)
  assert.equal(await page.locator('#login-password').inputValue(),'')
  const persisted = JSON.stringify(await context.storageState()) + await page.evaluate(
    () => JSON.stringify(sessionStorage) + document.body.innerText + location.href
  )
  assert.ok(![result.code,password,ticket.code].some(value => persisted.includes(value)))
  stage = 'explicit login'
  await page.fill('#login-password',password)
  const [auth,view] = await Promise.all([
    page.waitForResponse(login),page.waitForResponse(session),page.locator('button[type=submit]').click()
  ])
  assert.equal(auth.status(),200)
  const identity = await view.json()
  assert.ok(identity.authenticated && identity.publicRegistration && !identity.mustChangePassword)
  assert.ok(identity.user.username === username && identity.user.platformRole === 'user')
  const targets = await context.request.get(url+'/api/v2/targets',{
    headers:{'X-RC-Device':identity.deviceId},maxRedirects:0
  })
  assert.equal((await targets.json()).items.length,0)
  assert.ok(writes === 1 && logins === 1 && !blocked)
}

async function probe() {
  const input = await json(process.stdin)
  const browser = await chromium.launch({
    args:['--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1']
  })
  try { await test(browser,input) } finally { await browser.close() }
}
probe().catch(() => { process.stdout.write(stage); process.exitCode = 1 })
"""


async def browser(dist, url, ticket=None):
    frontend = ROOT / "frontend"
    if not (frontend / "node_modules").is_dir():
        frontend = dist.resolve().parent
    proc = await asyncio.create_subprocess_exec(
        "node",
        "-e",
        BROWSER,
        cwd=frontend,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        data = dict(url=url, enabled=bool(ticket), password=secrets.token_urlsafe(24), ticket=ticket)
        result, _ = await asyncio.wait_for(proc.communicate(json.dumps(data).encode()), 60)
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
    check(proc.returncode == 0, ("Chromium", result.decode().strip()))


def capability(view, enabled, authenticated):
    check(view["authenticated"] is authenticated, "authentication")
    check(
        view.get("publicRegistration") is True if enabled else "publicRegistration" not in view,
        "public registration flag",
    )


def denied(response, status, code=None):
    error(response, status)
    check(response.json()["code"] == (code or f"HTTP_{status}"), ("registration error code", status))
    check("set-cookie" not in response.headers, "no implicit session")


async def signup(guest, actor, db, path, url, dist):
    origin = {"Origin": url}
    password = secrets.token_urlsafe(24)
    data = dict(username=" Fixture-HTTP ", password=password)
    invite = await issue(actor, "fixture-invited")
    denied(await guest.post(REGISTER, json=data), 403)
    denied(await guest.post(REGISTER, headers=origin, json=dict(data, username="-invalid")), 422)
    for bad in (
        {"platformRole": "admin"},
        {"username": "a" * 41},
        {"password": "short"},
    ):
        denied(await guest.post(REGISTER, headers=origin, json=data | bad), 422, "INVALID_REQUEST")
    for reserved in ("  ADMIN ", invite["username"].upper()):
        result = await guest.post(REGISTER, headers=origin, json=dict(data, username=reserved))
        denied(result, 409)
        check(result.json()["detail"] == "此用户名不可用。", "unavailable name")
    check(db.execute("SELECT COUNT(*) FROM users").fetchone() == (1,), "refused forms")
    response = await guest.post(REGISTER, headers=origin, json=data)
    check(
        response.status_code == 201 and "x-rc-stub" not in response.headers,
        ("registration", response.status_code),
    )
    check(
        "no-store" in response.headers["cache-control"] and "set-cookie" not in response.headers,
        "private response",
    )
    payload = response.json()
    code = payload["code"]
    check(len(code) >= 32 and payload == dict(method="code", question=None, code=code), "one recovery code")
    capability(success(await guest.get(SESSION)), True, False)
    check((await guest.get("targets")).status_code == 401, "no automatic login")
    user, digest = db.execute(
        """SELECT id,code_digest FROM users u JOIN account_recovery r ON r.user_id=u.id WHERE username='fixture-http'"""
    ).fetchone()
    key = (path.parent / "session-key").read_bytes()
    expected = hmac.digest(key, f"codex-rc:account:self-recovery:{code}".encode(), "sha256").hex()
    check(hmac.compare_digest(digest, expected), "recovery belongs to registered user")
    check(not db.execute("SELECT 1 FROM devices WHERE user_id=?", (user,)).fetchone(), "no implicit device")
    async with login(url, path.parent, password, "fixture-http") as member:
        view = success(await member.get(SESSION))
        capability(view, True, True)
        check(
            view["user"] == dict(id=user, username="fixture-http", platformRole="user")
            and not view["mustChangePassword"],
            "ordinary account",
        )
        check(
            not success(await member.get("targets"))["items"] and "canUseLocal" not in view, "empty workspace"
        )
        error(await member.get(USERS), 403)
        check(success(await member.get(SETTINGS)) == dict(method="code", question=None), "no code readback")
    await browser(dist, url, invite)
    check(
        [row["id"] for row in success(await actor.get(TICKETS))["items"]] == [invite["id"]],
        "invitation preserved",
    )
    rows = db.execute("""SELECT u.username, w.id, r.code_digest FROM users u
        JOIN workspaces w ON w.owner_id=u.id JOIN memberships m ON m.user_id=u.id AND m.workspace_id=w.id
        JOIN account_recovery r ON r.user_id=u.id JOIN audit a ON a.object_id=u.id
        WHERE u.platform_role='user' AND u.enabled=1 AND m.role='owner'
        AND a.action='account.register' AND a.outcome='success' AND a.user_id IS NULL""").fetchall()
    check(
        len(rows) == 2
        and {r[0] for r in rows} == {"fixture-http", "fixture-browser"}
        and len({r[1] for r in rows}) == len({r[2] for r in rows}) == 2,
        "own workspaces, separate recoveries and audit",
    )


async def run(root, binary, dist):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    password = secrets.token_urlsafe(24)
    async with Fixture(root).listen() as host:
        modes = ("default", "environment", "config") if binary else ("default", "config")
        for mode in modes:
            enabled = mode != "default"
            if binary and mode == "config":
                with (root / "test.toml").open("a") as profile:
                    profile.write("public_registration = true\n")
            env = {"CODEX_RC_PUBLIC_REGISTRATION": "1"} if mode == "environment" else {}
            service = (
                start_rust(root, port, binary)
                if binary
                else start_python(root, port, dist, public_registration=enabled)
            )
            with (
                patch.dict(os.environ, env),
                service as (initial, cert, path),
                closing(sqlite3.connect(path)) as db,
            ):
                tls = ssl.create_default_context(cafile=str(cert))
                async with httpx.AsyncClient(
                    base_url=f"{url}/api/v2/",
                    verify=tls,
                    trust_env=False,
                    event_hooks={"response": [async_response]},
                ) as guest:
                    capability(success(await guest.get(SESSION)), enabled, False)
                    async with login(url, cert.parent, initial or password) as actor:
                        if initial:
                            await rotate(actor, initial, password)
                        capability(success(await actor.get(SESSION)), enabled, True)
                        if mode == "environment":
                            unavailable = await guest.post(
                                REGISTER,
                                headers={"Origin": url},
                                json=dict(username="admin", password=secrets.token_urlsafe(24)),
                            )
                            denied(unavailable, 409)
                        elif enabled:
                            await signup(guest, actor, db, path, url, dist)
                        else:
                            refused = await guest.post(
                                REGISTER,
                                headers={"Origin": url},
                                json=dict(username="closed", password=secrets.token_urlsafe(24)),
                            )
                            denied(refused, 404)
                            check(refused.json()["detail"] == "自助注册未开放。", "default closed")
                            await browser(dist, url)
                check(not db.execute("SELECT 1 FROM targets").fetchone(), "no target created")
                check(not db.execute("PRAGMA foreign_key_check").fetchall(), "foreign keys")
            coverage = "HTTP" if mode == "environment" else "HTTP and Chromium"
            print("PASS", "Rust" if binary else "Python", mode, coverage, flush=True)
        check(
            not host.auth and not host.frames and not host.commands and not host.channels, "no native access"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in (None, args.binary.resolve(strict=True)):
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(Path(tmp), binary, args.dist))
    finish()
