import assert from 'node:assert/strict'
import test from 'node:test'
import { sendLiveFrame } from '../live-transcript.mjs'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'

const base = '**/targets/east/threads/shared/'
const fixture = { assets: process.env.CODEX_RC_ECHO_ASSETS, viewport: { width: 390, height: 800 } }

async function inspectFrames(node) {
  await node.evaluate((original) => {
    const bubble = original.querySelector('.bubble')
    const picture = bubble.querySelector('img')
    const transcript = original.closest('.transcript')
    const count = () => transcript.querySelectorAll('.message.user').length
    const initial = count()
    const failures = []
    function sample() {
      if (!original.isConnected || bubble !== original.querySelector('.bubble')) failures.push('remounted')
      if (picture && (picture !== bubble.querySelector('img') || !picture.getAttribute('src')))
        failures.push('image replaced')
      if (!picture && !bubble.textContent.trim()) failures.push('empty')
      if (count() !== initial) failures.push('user row count changed')
    }
    const observer = new MutationObserver(sample)
    observer.observe(transcript, { childList: true, subtree: true, attributes: true })
    let frame
    function tick() {
      sample()
      frame = requestAnimationFrame(tick)
    }
    tick()
    window.checkEcho = () => {
      sample()
      observer.disconnect()
      cancelAnimationFrame(frame)
      return { failures, key: original.dataset.messageKey }
    }
  })
}

for (const mode of ['http', 'wss', 'image', 'unidentified', 'lost', 'rejected'])
  test('echo: stable bubble across ' + mode + ' confirmation', () =>
    withWorkspaceFixture(async (ctx) => {
      const { page, sessionRow, controls, commandWrites } = ctx
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      page.setDefaultTimeout(10000)
      await sessionRow('项目 A').locator('.thread-row').click()
      await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
      await controls.waitForLiveSelection('east', 'shared')
      const image = mode === 'image'
      const text = image ? '[image]' : '同文回显'
      controls.loseNext = mode === 'lost'
      controls.rejectNext = mode === 'rejected'
      const hold = Promise.withResolvers()
      await page.route(base + 'messages', async (route) => {
        await hold.promise
        await route.fallback()
      })
      if (image) {
        await page.route(base + 'items/sent-*', (route) =>
          route.fulfill({ status: 503, json: { code: 'TARGET_READ_UNAVAILABLE' } }),
        )
        const picker = page.waitForEvent('filechooser')
        await page.getByRole('button', { name: '添加附件', exact: true }).click()
        await (
          await picker
        ).setFiles({
          name: 'synthetic.png',
          mimeType: 'image/png',
          buffer: Buffer.from(
            'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGP4//8/AAX+Av4N70a4AAAAAElFTkSuQmCC',
            'base64',
          ),
        })
        await page.getByRole('button', { name: '预览图片 1', exact: true }).waitFor()
      } else await page.getByLabel('会话消息输入').fill(text)
      const request = page.waitForRequest(base + 'messages')
      const response = page.waitForResponse(base + 'messages')
      await page.locator('button.send').click()
      const id = (await request).postDataJSON().operationId
      const nativeId = 'sent-' + id
      const original = page.locator('.message.user:not([data-message-key])')
      const confirmed = page.locator('.message.user[data-message-key*="' + nativeId + '"]')
      const item = {
        id: nativeId,
        type: 'userMessage',
        text,
        clientId: id.replaceAll('-', '').toUpperCase(),
        ...(image ? { imageLines: [0] } : {}),
      }
      const echo = () => sendLiveFrame(controls, true, [{ id: 'turn', status: 'inProgress', items: [item] }])
      try {
        if (image) await original.locator('img').waitFor()
        await inspectFrames(original)
        if (mode === 'unidentified') {
          sendLiveFrame(controls, true, [
            { id: 'turn', status: 'inProgress', items: [{ ...item, clientId: null }] },
          ])
          await confirmed.getByRole('status', { name: '发送中' }).waitFor()
        }
        if (mode !== 'http' && mode !== 'rejected') {
          echo()
          await confirmed.waitFor()
          assert.equal(commandWrites.length, 0)
        }
      } finally {
        hold.resolve()
      }
      await response
      if (mode === 'rejected') {
        await original.getByRole('button', { name: '发送失败' }).waitFor()
        assert.deepEqual(await page.evaluate(() => window.checkEcho().failures), [])
        assert.equal(commandWrites.length, 1)
        return
      }
      await confirmed.waitFor()
      if (mode === 'lost') await page.getByRole('button', { name: '核对操作', exact: true }).waitFor()
      else await page.locator('.composer-stop:enabled').waitFor()
      // Repeat the authoritative echo and append a new agent item in a second frame.
      echo()
      echo()
      sendLiveFrame(controls, false, [
        {
          id: 'turn',
          status: 'inProgress',
          items: [{ id: 'followup', type: 'agentMessage', text: '回显结束标记' }],
        },
      ])
      await page.getByText('回显结束标记', { exact: true }).waitFor()
      assert.deepEqual(await page.evaluate(() => window.checkEcho()), {
        key: JSON.stringify(['turn', nativeId]),
        failures: [],
      })
      assert.equal(commandWrites.length, 1)
      // Another client may submit the identical text. Its native item remains separate.
      if (!image) {
        const first = await confirmed.elementHandle()
        sendLiveFrame(controls, false, [
          {
            id: 'turn',
            status: 'inProgress',
            items: [{ ...item, id: 'other-client', clientId: 'other-operation' }],
          },
        ])
        await page.locator('.message.user[data-message-key*="other-client"]').waitFor()
        assert.ok(await confirmed.evaluate((node, first) => node === first, first))
        assert.equal(await page.locator('.message.user').filter({ hasText: text }).count(), 2)
      }
    }, fixture),
  )

// Both targets use the same thread ID. A configuration or account change can
// invalidate old input even when neither the thread ID nor the epoch changed.
for (const mode of ['account', 'configuration']) {
  test('echo: rejected input cannot follow a changed ' + mode, () =>
    withWorkspaceFixture(async (ctx) => {
      const { page, controls, sessionRow, preferences, versions, targets, publish } = ctx
      page.setDefaultTimeout(8000)
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      const open = async (title) => {
        await ctx.showSessionList()
        await sessionRow(title).locator('.thread-row').click()
        await page.locator('.attach-button:enabled').waitFor()
      }
      const target = targets.find((item) => item.id === 'east')
      const bound = () =>
        page.waitForFunction(
          ({ account, revision }) => {
            const view = history.state?.codexRcOpenSession
            return view?.target === 'east' && view.account === account && view.revision === revision
          },
          { account: preferences.east.scope, revision: target.configRevision },
        )
      await open('项目 A')
      await bound()
      const input = page.getByLabel('会话消息输入')
      const rejected = '合成拒绝消息'
      const marker = page.getByRole('button', { name: '发送失败', exact: true })
      controls.rejectNext = true
      await input.fill(rejected)
      await page.locator('button.send:enabled').click()
      await marker.waitFor()
      await input.fill('旧绑定的草稿')
      await open('项目 B')
      await page.getByText('项目 B 最近消息', { exact: true }).waitFor()
      assert.equal(await marker.count(), 0)
      if (mode === 'account') {
        const changed = page.waitForResponse(
          (res) => res.url().endsWith('/targets/east/preferences') && res.request().method() === 'GET',
        )
        preferences.east.scope = 'c'.repeat(64)
        versions.east.preferencesRevision = 1
        publish()
        await (await changed).finished()
      } else {
        target.configRevision++
        ctx.a.title = '新环境配置'
        versions.east.revision++
        publish()
        await ctx.showSessionList()
        await sessionRow(ctx.a.title).waitFor()
      }

      // Check mutation batches as well as the final render. A stale retry
      // button must not be actionable while the control read is pending.
      await page.evaluate((text) => {
        window.staleEcho = false
        new MutationObserver(() => {
          if (document.querySelector('.transcript')?.textContent.includes(text)) window.staleEcho = true
        }).observe(document.body, { childList: true, subtree: true, characterData: true })
      }, rejected)
      await open(ctx.a.title)
      await bound()
      await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
      assert.equal(await marker.count(), 0)
      assert.equal(await page.evaluate(() => window.staleEcho), false)
      assert.equal(await input.inputValue(), '')
      assert.equal(ctx.commandWrites.length, 1)
    }, fixture),
  )
}

test('echo: a changed environment at preflight cannot receive the old preview', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow, targets, commandWrites } = ctx
    ctx.updateAttention(false, undefined, false)
    page.setDefaultTimeout(6000)
    await loginWorkspace(ctx)
    await sessionRow('项目 A').locator('.thread-row').click()
    await page.locator('.attach-button:enabled').waitFor()
    const input = page.getByLabel('会话消息输入')
    // Background reads while Playwright waits for an actionable button must
    // still see the old environment. Arm the change synchronously on click.
    await page.evaluate(() => {
      document.addEventListener(
        'click',
        (event) => {
          if (event.target.closest('button.send')) window.echoSendClicked = true
        },
        true,
      )
    })
    const east = targets.find((target) => target.id === 'east')
    const revision = east.configRevision
    await page.route('**/api/v2/targets', async (route) => {
      if (east.configRevision === revision && (await page.evaluate(() => window.echoSendClicked)))
        east.configRevision = revision + 1
      await route.fallback()
    })
    await input.fill('环境切换前的输入')
    await Promise.all([
      page.waitForResponse(base + 'control'),
      page.waitForResponse('**/api/v2/targets'),
      page.locator('button.send').click(),
    ])
    const refusal = page.getByText(/连接或会话状态已变化，请重新操作/)
    await refusal.waitFor()
    assert.equal(east.configRevision, revision + 1)
    // An alert lasting only until the catalog catches up is easy to miss.
    await page.waitForFunction(
      (revision) => history.state?.codexRcOpenSession?.revision === revision,
      east.configRevision,
    )
    await page.locator('.attach-button:enabled').waitFor()
    assert.ok(await refusal.isVisible())
    assert.equal(commandWrites.length, 0)
    assert.equal(await page.getByText('环境切换前的输入', { exact: true }).count(), 0)
    assert.equal(await input.inputValue(), '')
    await ctx.showSessionList()
    await sessionRow('项目 B').locator('.thread-row').click()
    await page.getByText('项目 B 最近消息', { exact: true }).waitFor()
    assert.equal(await refusal.count(), 0)
    assert.equal(commandWrites.length, 0)
  }, fixture))

for (const active of [false, true]) {
  test(
    'echo: an older same-text page cannot claim a pending or unknown ' + (active ? 'steer' : 'start'),
    () =>
      withWorkspaceFixture(async (ctx) => {
        const { page, controls, sessionRow, commandWrites, a } = ctx
        page.setDefaultTimeout(6000)
        ctx.updateAttention(false, undefined, false)
        if (active) Object.assign(a, { status: 'active', activeTurnId: 'turn' })
        const text = '同文旧输入'
        const prior = { id: 'earlier', type: 'userMessage', text }
        await page.route(base + 'transcript?*', (route) => {
          if (!new URL(route.request().url()).searchParams.has('cursor')) return route.fallback()
          return route.fulfill({
            json: {
              targetId: 'east',
              threadId: 'shared',
              epoch: ctx.versions.east.epoch,
              nextCursor: null,
              turns: [
                { id: active ? 'turn' : 'old', status: active ? 'inProgress' : 'completed', items: [prior] },
              ],
            },
          })
        })
        await loginWorkspace(ctx)
        await sessionRow('项目 A').locator('.thread-row').click()
        await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
        await controls.waitForLiveSelection('east', 'shared')
        controls.loseNext = true
        const hold = Promise.withResolvers()
        await page.route(base + 'messages', async (route) => {
          await hold.promise
          await route.fallback()
        })
        const same = page.locator('.message.user').filter({ hasText: text })
        const pending = same.and(page.locator(':not([data-message-key])'))
        const priorRow = page.locator('.message.user[data-message-key*="earlier"]')
        const readEarlier = async () => {
          await page.getByRole('button', { name: '加载更早消息' }).evaluate((el) => el.click())
          await priorRow.waitFor()
          assert.equal(await same.count(), 2)
          assert.equal(await pending.count(), 1)
        }
        await page.getByLabel('会话消息输入').fill(text)
        const request = page.waitForRequest(base + 'messages')
        let operationId
        try {
          await page.locator('button.send:enabled').click()
          const body = (await request).postDataJSON()
          operationId = body.operationId
          assert.equal(body.expectedTurnId, active ? 'turn' : null)
          if (active) await readEarlier()
        } finally {
          hold.resolve()
        }
        const unknown = page.getByRole('button', { name: '发送结果待核对', exact: true })
        await unknown.waitFor()
        if (!active) await readEarlier()
        assert.equal(await pending.getByRole('button', { name: '发送结果待核对' }).count(), 1)
        // An uncorrelated message from a terminal is not a receipt either.
        const other = { ...prior, id: 'external', clientId: null }
        sendLiveFrame(controls, true, [{ id: 'turn', status: 'inProgress', items: [other] }])
        const native = page.locator('.message.user[data-message-key*="external"]')
        await native.waitFor()
        assert.equal(await same.count(), 3)
        assert.equal(await pending.getByRole('button', { name: '发送结果待核对' }).count(), 1)
        // A real echo binds only the local line. The journal stays unresolved.
        sendLiveFrame(controls, true, [
          {
            id: 'turn',
            status: 'inProgress',
            items: [other, { ...prior, id: 'actual', clientId: operationId }],
          },
        ])
        await page.locator('.message.user[data-message-key*="actual"]').waitFor()
        assert.equal(await same.count(), 3)
        assert.equal(await native.count(), 1)
        assert.equal(await priorRow.count(), 1)
        assert.equal(await pending.count(), 0)
        await page.getByRole('button', { name: '核对操作', exact: true }).waitFor()
        assert.equal(commandWrites.length, 1)
      }, fixture),
  )
}
