// Never arm a real or synthetic approval. The 401 comes from the actual
// service. 403 and 404 are controlled H091 responses for this same target.
import assert from 'node:assert/strict'
import { isDeepStrictEqual as same } from 'node:util'
import { api, narrow, button, pair, check } from './registry_fixture.mjs'
import { client, ids, one, stage, until, completeIndex } from './interaction_pair.mjs'
import { observe, switchInline, inline } from './interaction_approvals_pair.mjs'

const [presentation, reason] = process.env.RC_TASK_SCENARIO.split('-')
const inside = presentation === 'inline'
const status = { expired: 401, forbidden: 403, missing: 404 }[reason]
const noDecision = (p) =>
  !ids.size && !p.outgoing.length && !p.armed && !p.writes.some((r) => r.endsWith('/responses'))

async function establish(p) {
  const reads = observe(p, p.first, 0)
  if (inside) await switchInline(p)
  else {
    const session = p.page.waitForResponse(api + 'auth/session')
    await p.page.reload()
    assert.equal((await (await session).json()).deviceId, p.device)
  }
  const deny = button(inside ? inline(p) : p.dock, '拒绝')
  await deny.waitFor()
  await completeIndex(p, (i) => one(one(i.items)?.pendingKeys) === p.first.key)
  assert.ok((await deny.isEnabled()) && (await reads()) && noDecision(p))
}
async function run(p) {
  const { page } = p
  await establish(p)
  const url = p.path + '/interactions'
  const session = api + 'auth/session'
  const answer = page.waitForResponse((r) => r.url() === url && r.status() === status)
  const auth = status === 401 ? page.waitForResponse(session) : null
  const release = Promise.withResolvers()
  let wait = false,
    valid = false,
    first
  const seen = []
  page.on('response', (r) => {
    if ([401, 403, 404].includes(r.status())) first ??= r
  })
  // During the immediate reaction a later successful catalogue refresh
  // must not mask the removed row. Resume those unrelated reads afterward.
  await page.route('**/*', async (route) => {
    const req = route.request()
    if (req.method() === 'GET' && req.url() !== session && req.url() !== url && wait) {
      seen.push(req)
      await release.promise
    }
    await route.fallback()
  })
  if (status === 401) {
    wait = true
    await page.context().clearCookies({ name: '__Host-rc-login-' + new URL(api).port })
  } else {
    await page.route(
      url,
      async (route) => {
        if (route.request().method() !== 'GET') return route.abort()
        const fresh = await route.fetch({ maxRedirects: 0, maxRetries: 0 })
        const data = await fresh.json()
        valid =
          fresh.ok() &&
          data.targetId === p.target &&
          data.threadId === p.thread &&
          data.epoch === p.epoch &&
          data.attached &&
          !data.pendingUncertain &&
          same(one(data.pending), p.first)
        wait = true
        await route.fulfill({ status, json: { detail: 'fixture access denied' } })
      },
      { times: 1 },
    )
  }
  try {
    const result = await answer
    assert.ok(
      result === first &&
        result.request().method() === 'GET' &&
        result.request().headers()['x-rc-device'] === p.device,
    )
    if (status === 401) {
      const identity = await auth
      await page.getByRole('heading', { name: '登录工作台' }).waitFor()
      valid =
        identity.ok() &&
        (await identity.json()).authenticated === false &&
        !(await page.locator('.workspace').count())
    } else {
      await p.row.waitFor({ state: 'detached' })
      const notice = page.getByText('会话授权已变化，正在重新核对目录。', { exact: true })
      await notice.waitFor({ state: 'attached' })
      await until(() =>
        seen.some(
          (req) =>
            req.url() === api + 'targets' ||
            req.url() === p.base + '/pending' ||
            req.url() === p.base + '/active-threads' ||
            req.url().startsWith(p.base + '/threads?'),
        ),
      )
      valid = valid && (await page.locator('.workspace').isVisible())
      // Hold the catalog response until access loss has closed the current chat.
      if (inside) {
        assert.equal(await page.getByText('alpha paired message', { exact: true }).count(), 0)
        assert.equal(await page.getByLabel('会话消息输入', { exact: true }).count(), 0)
      }
      await notice.waitFor()
      assert.equal(await notice.evaluate((el) => !!el.closest('[inert]')), false)
    }
    await p.dock.waitFor({ state: 'detached' })
    await inline(p).waitFor({ state: 'detached' })
    check(
      inside ? 'W18-712' : status === 401 ? 'W18-651' : status === 403 ? 'W18-652' : 'W18-653',
      valid && !(await p.row.count()) && !(await button(page, '拒绝').count()) && noDecision(p),
      (inside ? '会话内模式' : '浮窗模式') +
        (status === 401
          ? '删除本临时设备 Cookie，真实 H091 首先返回 401，原 H027 核实已匿名，工作台和旧题撤下'
          : '真实 H091 读取后受控改为 ' +
            status +
            '。原题和行先撤下，保留工作台并安排重新核对，暂缓后续目录读取以观察即时结果') +
        (inside && status !== 401 ? '。旧正文和输入已撤下，警报可见并可访问' : '') +
        '，未派发',
    )
    await stage('withdraw')
  } finally {
    wait = false
    release.resolve()
  }
}
await pair(() => client(narrow, run))
