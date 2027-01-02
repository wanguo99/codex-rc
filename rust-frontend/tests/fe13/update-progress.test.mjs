import assert from 'node:assert/strict'
import test from 'node:test'
import {
  button,
  current,
  key,
  open,
  prior,
  receipt,
  start,
  submit,
  view,
  visible,
  workspace,
} from './update-fixture.mjs'

for (const [label, reply] of [
  ['W24-667 network', null],
  ['W24-668 server', { status: 503, json: { detail: '模拟中断' } }],
  ['W24-669 malformed', { body: 'invalid reply' }],
]) {
  test(label + ' W24-670 one check, read the matching status without replay', () =>
    workspace(async ({ page, calls, model, writes, progress }) => {
      const panel = await open(page, true)
      const check = button(panel, '立即检查')
      await visible(start(panel))
      const hold = Promise.withResolvers()
      let n = 0
      model.reply = async (cmd) => {
        if (cmd) return reply
        await hold.promise
        n++
        return {
          json: {
            ...view,
            operationId: writes()[0].operationId,
            state: n === 1 ? 'checking' : 'completed',
            latest: n === 1 ? '0.1.0' : '0.2.0',
          },
        }
      }
      try {
        await submit(check)
        await visible(panel.getByText('正在核对检查结果…'))
        assert.ok(await check.isDisabled())
        assert.equal(await start(panel).count(), 0)
        assert.equal(await panel.locator('a[href*="releases/tag"]').count(), 0)
      } finally {
        hold.resolve()
      }
      await visible(panel.getByText('正在检查更新…'))
      await visible(panel.getByText(/发现新版 v0\.2\.0/))
      assert.equal(await progress.count(), 0)
      assert.equal(await receipt(page), null)
      assert.ok(await check.isEnabled())
      assert.equal(writes()[0].action, 'check')
      assert.deepEqual(
        calls.map((c) => c.method),
        ['GET', 'POST', 'GET', 'GET'],
      )
    }),
  )
}

for (const [settings, source, terminal, outcome] of [
  [false, 'github', 'completed', '升级成功'],
  [true, 'github', 'failed', '升级失败'],
  [false, 'local', 'rolledBack', '升级失败'],
  [true, 'local', 'interrupted', '更新中断，请核对服务版本'],
]) {
  const local = source === 'local'
  const target = local ? 'b'.repeat(40) : view.latest
  const issue = settings ? (local ? 'W24-627' : 'W24-626') : local ? 'W24-613' : 'W24-612'
  test(issue + ' W24-673 W24-683..686 binding and terminal ' + terminal, () =>
    workspace(
      async ({ page, writes, model, progress }) => {
        const panel = await open(page, settings)
        const check = button(panel, settings ? '立即检查' : '检查更新')
        await visible(start(panel))
        if (local) {
          await visible(panel.getByText(/本地构建 v0\.1\.0 · bbbbbbbb/))
          assert.equal(await panel.locator('a[href*="releases/tag"]').count(), 0)
          assert.equal(await panel.getByLabel('软件源').count(), 0)
          if (settings)
            assert.ok(
              (await panel.innerText()).includes(
                await page.evaluate((n) => new Date(n * 1000).toLocaleString(), view.checkedAt),
              ),
            )
        }
        const posted = Promise.withResolvers()
        const release = Promise.withResolvers()
        const requested = Promise.withResolvers()
        model.reply = async (cmd) => {
          if (cmd) {
            requested.resolve(cmd)
            await posted.promise
          } else await release.promise
          return { json: { ...view, operationId: writes()[0].operationId, state: cmd ? 'queued' : terminal } }
        }
        try {
          await submit(start(panel))
          await visible(progress.getByText('正在提交更新…'))
          const cmd = await requested.promise
          assert.deepEqual(cmd, { action: 'install', target, operationId: cmd.operationId })
          assert.equal(await receipt(page), cmd.operationId)
          assert.ok(await check.isDisabled())
          assert.equal(await start(panel).count(), 0)
          posted.resolve()
          await visible(progress.getByText('正在准备更新…'))
          if (settings) await page.setViewportSize({ width: 375, height: 650 })
          await button(progress, '收起更新进度').click()
          await progress.waitFor({ state: 'detached' })
          assert.equal(await receipt(page), cmd.operationId)
          await button(panel, '更新中').click()
          await visible(progress.getByText('正在准备更新…'))
          assert.equal(writes().length, 1)
          await button(progress, '收起更新进度').click()
        } finally {
          posted.resolve()
          release.resolve()
        }
        await visible(progress.getByText(outcome, { exact: true }))
        assert.equal(await receipt(page), null)
        assert.equal(await progress.locator('progress').count(), 0)
        assert.equal(await button(panel, '更新中').count(), 0)
        assert.equal(await page.locator('.toast').filter({ hasText: outcome }).count(), 0)
        assert.equal(writes().length, 1)
        assert.ok(await check.isEnabled())
      },
      { initial: { ...view, source, localCommit: local ? target : null } },
    ),
  )
}

test('W24-674 W24-678 W24-679 memory survives blocked storage and two lost replies', () =>
  workspace(
    async ({ page, writes, calls, model, progress }) => {
      const dialog = await open(page)
      await visible(start(dialog))
      let reads = 0
      model.reply = (cmd) => {
        if (cmd) return { status: 503, json: { detail: '模拟服务重启' } }
        if (!reads++) return null
        return { json: { ...view, state: 'completed', operationId: writes()[0].operationId } }
      }
      await start(dialog).click()
      await visible(progress.getByText('正在重新连接，核对更新进度…'))
      assert.equal(await page.evaluate((key) => Object.keys(sessionStorage).includes(key), key), false)
      await visible(progress.getByText('升级成功'))
      assert.deepEqual(
        calls.map((c) => c.method),
        ['GET', 'POST', 'GET', 'GET'],
      )
    },
    {
      before: (page) =>
        page.addInitScript((key) => {
          for (const name of ['getItem', 'setItem', 'removeItem']) {
            const fn = Storage.prototype[name]
            Storage.prototype[name] = function (k, ...args) {
              if (k === key && this === sessionStorage) throw Error('restricted receipt')
              return fn.call(this, k, ...args)
            }
          }
        }, key),
    },
  ))

test('W24-675 W24-681 restore from this tab and reject another finished install', async () => {
  const first = Promise.withResolvers()
  await workspace(
    async ({ page, calls, progress }) => {
      try {
        await visible(progress.getByText('正在核对更新状态…'))
        assert.equal(await receipt(page), prior)
        assert.equal(calls.length, 1)
      } finally {
        first.resolve({ ...view, state: 'completed', operationId: current })
      }
      await visible(progress.getByText('未核对到本次更新，请确认版本'))
      assert.equal(await receipt(page), null)
      assert.equal(await progress.getByText('升级成功').count(), 0)
      assert.deepEqual(
        calls.map((c) => c.method),
        ['GET'],
      )
    },
    {
      initial: first.promise,
      before: (page) =>
        page.addInitScript(({ key, prior }) => sessionStorage.setItem(key, prior), { key, prior }),
    },
  )
})

test('W24-676 a rejected installation clears the tab receipt and ends waiting', () =>
  workspace(async ({ page, calls, model, progress }) => {
    const panel = await open(page, true)
    await visible(start(panel))
    model.reply = () => ({ status: 409, json: { detail: '模拟候选变化' } })
    await submit(start(panel))
    await visible(progress.getByText('升级失败'))
    assert.equal(await receipt(page), null)
    assert.equal(await button(panel, '更新中').count(), 0)
    assert.ok(await button(panel, '立即检查').isEnabled())
    assert.deepEqual(
      calls.map((c) => c.method),
      ['GET', 'POST'],
    )
  }))

test('W24-677 W24-696..710 progress uses observed bytes and returns to the same receipt', () =>
  workspace(async ({ page, model, progress, writes }) => {
    const panel = await open(page, true)
    await visible(start(panel))
    await page.setViewportSize({ width: 375, height: 650 })
    const gates = Array.from({ length: 12 }, () => Promise.withResolvers())
    let sent = 0,
      step = 0
    model.reply = async (cmd) => {
      if (cmd) return null
      const snapshot = await gates[sent++].promise
      return { json: { ...view, ...snapshot, operationId: writes()[0].operationId } }
    }
    const stage = async (snapshot, message, percent) => {
      gates[step++].resolve(snapshot)
      const status = progress.getByRole('status')
      await visible(status.filter({ hasText: message }))
      const meter = progress.locator('progress')
      assert.equal(await meter.getAttribute('value'), percent ?? null)
      assert.equal(await progress.locator('small').count(), percent ? 1 : 0)
    }
    try {
      await start(panel).click()
      await visible(progress.getByText('正在重新连接，核对更新进度…'))
      assert.equal(await receipt(page), writes()[0].operationId)
      assert.ok(
        await progress.evaluate((el) => {
          const box = el.getBoundingClientRect()
          return (
            el.parentElement === document.body &&
            getComputedStyle(el).pointerEvents === 'none' &&
            getComputedStyle(el.querySelector('button')).pointerEvents === 'auto' &&
            box.width <= 320 &&
            box.left >= 0 &&
            box.right <= innerWidth
          )
        }),
      )
      await panel.getByRole('tab', { name: '外观' }).click()
      await visible(panel.getByRole('button', { name: '恢复默认' }))
      const download = { state: 'downloading', totalBytes: 3000000, downloadedBytes: 1000000 }
      await stage(download, '正在下载更新包', '33')
      assert.equal(await progress.locator('small').textContent(), '1.0 / 3.0 MB · 33%')
      await stage({ ...download, source: 'local', downloadedBytes: 3000000 }, '正在读取本地更新包', '100')
      assert.equal(await progress.getByText('升级成功').count(), 0)
      assert.equal(await receipt(page), writes()[0].operationId)
      for (const [index, fault] of [
        { downloadedBytes: null },
        { totalBytes: 0 },
        { downloadedBytes: -1 },
        { downloadedBytes: 4000000 },
      ].entries()) {
        const local = index % 2 === 1
        await stage(
          { ...download, ...fault, source: local ? 'local' : 'github' },
          local ? '正在读取本地更新包' : '正在下载更新包',
        )
      }
      await stage({ ...download, state: 'verifying' }, '正在校验更新包')
      await stage({ state: 'switching', installPhase: 'installing' }, '正在备份并安装更新')
      await stage({ state: 'switching' }, '正在安装并重启服务')
      await stage({ state: 'switching', installPhase: 'restarting' }, '正在重启服务，等待连接…')
      gates[step++].resolve({ state: 'interrupted' })
      await visible(progress.getByText('更新中断，请核对服务版本'))
      assert.equal(await progress.locator('progress').count(), 0)
      assert.equal(writes().length, 1)
    } finally {
      for (const gate of gates) gate.resolve({ state: 'interrupted' })
    }
  }))
