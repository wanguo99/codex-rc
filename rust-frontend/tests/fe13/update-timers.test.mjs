import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { button, open, receipt, start, view, visible, workspace } from './update-fixture.mjs'

// Capture only the deadline paired with an update fetch and the monitor's next
// scheduled callback. Other requests and the workspace clock continue normally.
function instrument(page) {
  return page.addInitScript(() => {
    const later = window.setTimeout.bind(window)
    const cancel = window.clearTimeout.bind(window)
    const send = window.fetch.bind(window)
    const active = new Map()
    let deadline,
      scheduling = false
    const observe = (window.updateClock = {
      mode: '',
      drop: false,
      requests: [],
      timers: () => [...active.values()].map((x) => x.delay),
      fire(delay) {
        for (const [id, timer] of active)
          if (timer.delay === delay) {
            window.clearTimeout(id)
            timer.run()
            return
          }
        throw Error('Missing update delay ' + delay)
      },
    })
    window.clearTimeout = (id) => {
      active.delete(id)
      cancel(id)
    }
    window.setTimeout = (fn, delay, ...args) => {
      const run = () => fn(...args)
      if (delay === 25000) {
        const id = later(run, delay)
        deadline = { id, run, delay }
        queueMicrotask(() => {
          deadline = undefined
        })
        return id
      }
      if (scheduling && [500, 1200, 3000, 5000, 30000, 300000].includes(delay)) {
        if (delay !== 5000) scheduling = false
        const id = later(() => {}, 120000)
        active.set(id, { run, delay })
        return id
      }
      return later(fn, delay, ...args)
    }
    window.fetch = async (url, init) => {
      if (url === '/api/v2/auth/session' && observe.drop) {
        const me = await (await send(url, init)).json()
        return Response.json({ ...me, manageUpdates: false })
      }
      if (url !== '/api/v2/admin/updates') return send(url, init)
      const mode = observe.mode
      observe.mode = ''
      const entry = { deadline: deadline?.delay ?? null, aborted: false, mode }
      observe.requests.push(entry)
      if (deadline) active.set(deadline.id, deadline)
      init.signal.addEventListener(
        'abort',
        () => {
          entry.aborted = true
        },
        { once: true },
      )
      const response = await send(url, init)
      if (mode === 'timeout') {
        return new Promise((_, reject) => {
          init.signal.addEventListener(
            'abort',
            () => {
              scheduling = true
              reject(init.signal.reason)
            },
            { once: true },
          )
          entry.waiting = true
        })
      }
      if (mode === 'late')
        await new Promise((resolve) => {
          observe.release = resolve
          entry.waiting = true
        })
      const json = response.json.bind(response)
      response.json = async () => {
        const result = await json()
        if (!init.signal.aborted) scheduling = true
        return result
      }
      return response
    }
  })
}

const mode = (page, value) => page.evaluate((value) => (window.updateClock.mode = value), value)
const fire = (page, ms) => page.evaluate((ms) => window.updateClock.fire(ms), ms)
const waiting = (page) => page.waitForFunction(() => window.updateClock.requests.at(-1)?.waiting)
async function timers(page, ...expected) {
  await page.waitForFunction((ms) => window.updateClock.timers().includes(ms), expected[0])
  assert.deepEqual(await page.evaluate(() => window.updateClock.timers()), expected)
}

for (const action of ['check', 'install']) {
  test('W24-658 W24-660 W24-663..665 W24-687..693 browser polling ' + action, () =>
    workspace(
      async ({ page, calls, model, progress, writes }) => {
        const panel = await open(page, true)
        const check = button(panel, '立即检查')
        const install = action === 'install'
        await visible(start(panel))
        await timers(page, 300000)
        const save = button(panel, '保存更新策略')
        model.reply = (cmd) => ({ json: { ...view, ...cmd.settings, revision: cmd.operationId } })
        await save.click()
        await visible(panel.getByText('更新策略已保存'))
        await timers(page, 300000)
        const revision = writes()[0].operationId
        let done = false
        model.reply = () => ({
          json: {
            ...view,
            revision,
            state: done ? 'completed' : 'queued',
            operationId: writes()[1].operationId,
          },
        })
        await mode(page, 'timeout')
        await (install ? start(panel) : check).click()
        await waiting(page)
        assert.ok(await check.isDisabled())
        assert.ok(await save.isDisabled())
        await timers(page, 25000)
        await fire(page, 25000)
        if (install) {
          await visible(progress.getByText('正在重新连接，核对更新进度…'))
          assert.equal(await receipt(page), writes()[1].operationId)
        } else await visible(panel.getByText('正在核对检查结果…'))
        for (let i = 0; i < 3; i++) {
          await timers(page, 500)
          await fire(page, 500)
        }
        if (install) {
          await timers(page, 1200)
          await button(progress, '收起更新进度').click()
          await fire(page, 1200)
        }
        await timers(page, 3000)
        done = true
        await fire(page, 3000)
        if (install) {
          await visible(progress.getByText('升级成功'))
          await timers(page, 5000, 300000)
          await fire(page, 5000)
          await progress.waitFor({ state: 'detached' })
        }
        await timers(page, 300000)
        assert.ok(await check.isEnabled())
        assert.deepEqual(
          writes().map((x) => x.action),
          ['configure', action],
        )
        assert.equal(await receipt(page), null)
        await mode(page, 'timeout')
        await fire(page, 300000)
        await waiting(page)
        await timers(page, 25000)
        await fire(page, 25000)
        await visible(panel.getByRole('alert').filter({ hasText: '网络连接异常' }))
        await timers(page, 30000)
        await fire(page, 30000)
        await timers(page, 300000)
        assert.equal(await panel.getByRole('alert').count(), 0)
        assert.deepEqual(
          await page.evaluate(() => window.updateClock.requests.map((r) => r.deadline)),
          calls.map((c) => (c.cmd?.action === 'configure' ? null : 25000)),
        )
        assert.deepEqual(
          calls.map((c) => c.method),
          ['GET', 'POST', 'POST', ...Array(install ? 7 : 6).fill('GET')],
        )
      },
      { before: instrument },
    ),
  )
}

test('W24-656 W24-657 W24-659 revoke access during late reads without dropping a pending install', () =>
  workspace(
    async ({ page, model, writes, progress }) => {
      const panel = await open(page, true)
      await visible(start(panel))
      await mode(page, 'late')
      await fire(page, 300000)
      await waiting(page)
      model.reply = (cmd) => ({
        json: { ...view, state: 'queued', operationId: cmd?.operationId ?? writes()[0].operationId },
      })
      await start(panel).click()
      await visible(progress.getByText('正在准备更新…'))
      assert.ok(await page.evaluate(() => window.updateClock.requests[1].aborted))
      await page.evaluate(() => window.updateClock.release())
      await timers(page, 500)
      await mode(page, 'late')
      await fire(page, 500)
      await waiting(page)
      await page.evaluate(() => {
        window.updateClock.drop = true
        document.dispatchEvent(new Event('visibilitychange'))
      })
      await progress.waitFor({ state: 'detached' })
      assert.equal(await button(panel, '立即检查').count(), 0)
      assert.equal(await receipt(page), writes()[0].operationId)
      assert.ok(await page.evaluate(() => window.updateClock.requests.at(-1).aborted))
      await page.evaluate(async () => {
        window.updateClock.release()
        await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))
      })
      assert.deepEqual(await page.evaluate(() => window.updateClock.timers()), [])
      assert.equal(await progress.count(), 0)
      assert.equal(writes().length, 1)
    },
    { before: instrument },
  ))

test('W24-662 a planned interruption blocks changes before dispatch', async () => {
  let hold = false
  await workspace(
    async ({ page, model, controls, writes, progress }) => {
      const panel = await open(page, true)
      await visible(start(panel))
      hold = true
      model.reply = () => ({ status: 500, json: { detail: 'unexpected update write' } })
      const release = Promise.withResolvers()
      await page.route('**/api/v2/auth/session', async (r) => {
        await release.promise
        return r.fallback()
      })
      try {
        await controls.eventSocket.close({ code: 1012 })
        await visible(page.getByText('服务重启中，正在自动重连…', { exact: true }))
        await start(panel).click()
        await visible(progress.getByText('升级失败'))
        assert.equal(await receipt(page), null)
        await button(panel, '立即检查').click()
        await visible(panel.getByRole('alert').filter({ hasText: '连接状态待核对' }))
        await button(panel, '保存更新策略').click()
        await visible(panel.getByRole('alert').filter({ hasText: '连接状态待核对' }))
        assert.deepEqual(writes(), [])
      } finally {
        release.resolve()
      }
    },
    { holdVersions: () => hold },
  )
})

test('W01-020 W01-021 paired deployment probe shares its deadline and retries with a bounded delay', () =>
  withWorkspaceFixture(async ({ page, origin }) => {
    page.setDefaultTimeout(7000)
    await page.addInitScript(() => {
      const schedule = window.setTimeout.bind(window)
      const clear = window.clearTimeout.bind(window)
      const fetch = window.fetch.bind(window)
      let check
      const rounds = []
      const waits = []
      const clock = (window.publicClock = { rounds, waits, identities: 0 })
      window.setTimeout = (callback, delay, ...args) => {
        if (delay === 12000 && !clock.identities) {
          const id = schedule(() => {}, 60000)
          check = { id, delay, run: () => callback(...args) }
          return id
        }
        if (
          !clock.identities &&
          rounds.at(-1)?.signal.aborted &&
          [500, 1000, 2000, 4000, 5000].includes(delay)
        ) {
          const id = schedule(() => {}, 60000)
          waits.push({
            delay,
            run: () => {
              clear(id)
              callback(...args)
            },
          })
          return id
        }
        return schedule(callback, delay, ...args)
      }
      window.clearTimeout = (id) => {
        if (check?.id === id) check.cleared = true
        clear(id)
      }
      window.fetch = async (url, init) => {
        if (url === '/api/v2/auth/session') clock.identities++
        if (url === '/api/v2/deployment') {
          rounds.push({ signal: init.signal, timer: check })
          if (rounds.length === 1)
            return new Promise((_, reject) =>
              init.signal.addEventListener('abort', () => reject(init.signal.reason), { once: true }),
            )
          if (rounds.length <= 5) return new Response('offline', { status: 503 })
        }
        if (url === '/api/v2/auth/session?capabilities=browser-login')
          rounds.at(-1).paired = rounds.at(-1).signal === init.signal
        return fetch(url, init)
      }
    })
    await page.goto(origin, { waitUntil: 'commit' })
    await page.waitForFunction(() => window.publicClock?.rounds[0]?.paired)
    assert.equal(await page.evaluate(() => window.publicClock.rounds[0].timer.delay), 12000)
    await page.evaluate(() => window.publicClock.rounds[0].timer.run())
    await visible(page.getByText(/暂时无法连接 Codex RC/))
    const times = [500, 1000, 2000, 4000, 5000]
    for (const [i, delay] of times.entries()) {
      await page.waitForFunction((i) => window.publicClock.waits.length === i + 1, i)
      assert.deepEqual(
        await page.evaluate((i) => {
          const { rounds, waits, identities } = window.publicClock
          const entry = rounds[i]
          return [waits[i].delay, entry.paired, entry.timer.cleared, entry.signal.aborted, identities]
        }, i),
        [delay, true, true, true, 0],
      )
      await page.evaluate((i) => window.publicClock.waits[i].run(), i)
    }
    await visible(page.getByRole('heading', { name: '登录工作台' }))
    assert.deepEqual(
      await page.evaluate(() => [window.publicClock.rounds.length, window.publicClock.identities]),
      [6, 1],
    )
  }))
