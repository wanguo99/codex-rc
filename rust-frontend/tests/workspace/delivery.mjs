import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'
import { loggedIn } from './logged-in.mjs'
import { assertImmediateSend, assertFailedSend, assertAnswerDelivery } from './outgoing.mjs'

for (const quotaRecovery of [null, 'waiting', 'unavailable', 'ready'])
  test('delivery: native failure permits only a manual next turn · ' + quotaRecovery, () =>
    withWorkspaceFixture(
      async (ctx) => {
        const { page, controls, commandWrites, sessionRow } = ctx
        ctx.updateAttention(false, undefined, false)
        controls.controlStatusOverride = { status: 'systemError', quotaRecovery }
        await loginWorkspace(ctx)
        const failureMessage = quotaRecovery ? 'Usage limit exceeded' : 'unexpected status 403 Forbidden'
        await page.route('**/threads/shared/transcript*', (route) =>
          route.fulfill({
            json: {
              targetId: 'east',
              epoch: 'east-epoch',
              threadId: 'shared',
              nextCursor: null,
              turns: [
                {
                  id: 'failed-turn',
                  status: 'failed',
                  failureMessage,
                  items: [{ type: 'userMessage', id: 'original', text: '原始输入' }],
                },
              ],
            },
          }),
        )
        await sessionRow('项目 A').locator('.thread-row').click()
        const bubble = page.locator('.turn-failure')
        await bubble.waitFor()
        assert.equal(await bubble.innerText(), failureMessage)
        const input = page.getByLabel('会话消息输入')
        await input.fill('手动继续')
        assert.equal(commandWrites.length, 0)
        const write = page.waitForRequest('**/targets/east/threads/shared/messages')
        await page.locator('button.send').click()
        const body = (await write).postDataJSON()
        assert.equal(body.expectedTurnId, null)
        assert.equal(body.text, '手动继续')
      },
      { viewport: { width: quotaRecovery ? 1280 : 375, height: 800 } },
    ),
  )

test('delivery: instant mobile preview and early native echo', () =>
  withWorkspaceFixture(assertImmediateSend, { hasTouch: true }))
test('delivery: long messages, refusal, recovery and a lost receipt', () =>
  withWorkspaceFixture(assertFailedSend))
for (const mode of ['dock', 'inline', 'rejected', 'secret'])
  test('delivery: async answer · ' + mode, () =>
    withWorkspaceFixture((ctx) => assertAnswerDelivery(ctx, mode)),
  )

// A first socket snapshot arriving after the HTTP catalog triggers its own
// reconciliation. Start it before sending so even a slow CI worker can tell
// this read apart from one caused by the message.
async function withInitialReconciliation(overlap, run) {
  let holdVersions = true
  const catalog = '**/targets/east/threads?*'
  await withWorkspaceFixture(
    async (ctx) => {
      const { page } = ctx
      const initial = page.waitForResponse(catalog)
      await loginWorkspace(ctx)
      assert.ok((await initial).ok())
      const gate = Promise.withResolvers()
      await page.route(
        catalog,
        async (route) => {
          await gate.promise
          await route.fallback()
        },
        { times: 1 },
      )
      try {
        const started = page.waitForRequest(catalog)
        // A socket that opens later will publish its own initial snapshot.
        holdVersions = false
        ctx.publish()
        const request = await started
        assert.equal(ctx.commandWrites.length, 0)
        async function finish() {
          gate.resolve()
          assert.ok((await request.response())?.ok())
        }
        if (!overlap) await finish()
        await run(ctx, overlap ? finish : undefined)
        assert.equal(ctx.controls.mostSockets, 1)
      } finally {
        gate.resolve()
      }
    },
    { holdVersions: () => holdVersions },
  )
}

async function checkLateReply(overlap) {
  await withInitialReconciliation(overlap, async ({ page, sessionRow, commandWrites }, finish) => {
    const prompt = '模拟延迟保存的新消息'
    let showEcho = false
    let continueReply = false
    let readsAfterSend = 0
    let catalogReads = 0
    let releaseCatalog
    const delayedCatalog = new Promise((resolve) => (releaseCatalog = resolve))
    await page.route('**/targets/east/threads/shared/transcript?*', (route) => {
      const operation = commandWrites[0]?.body.operationId
      if (operation) readsAfterSend++
      const items = Array.from({ length: 12 }, (_, i) => ({
        id: 'prior-' + i,
        type: 'agentMessage',
        text: '已有历史 ' + i + '。'.repeat(400),
      }))
      return route.fulfill({
        json: {
          targetId: 'east',
          threadId: 'shared',
          epoch: 'east-epoch',
          turns: [
            {
              id: 'prior-turn',
              status: 'completed',
              items: [...items, { id: 'prior-output', type: 'agentMessage', text: '此前输出' }],
            },
            ...(operation
              ? [
                  {
                    id: 'fixture-active',
                    status: 'inProgress',
                    items: [
                      ...(showEcho
                        ? [{ id: 'native-input', type: 'userMessage', text: prompt, clientId: null }]
                        : []),
                      {
                        id: 'anchor',
                        type: 'agentMessage',
                        text: showEcho
                          ? '合成输出已补齐'
                          : continueReply
                            ? '合成输出仍在继续'
                            : '合成输出已开始',
                      },
                    ],
                  },
                ]
              : []),
          ],
          nextCursor: null,
        },
      })
    })
    await page.route('**/targets/east/threads?*', async (route) => {
      if (commandWrites.length) {
        catalogReads++
        await delayedCatalog
        await route.abort('aborted').catch(() => {})
      } else await route.fallback()
    })
    try {
      await sessionRow('项目 A').click()
      const transcript = page.getByRole('region', { name: '会话消息', exact: true })
      await transcript.getByText('此前输出', { exact: true }).waitFor()
      const composer = page.getByLabel('会话消息输入')
      await composer.fill(prompt)
      await page.getByRole('button', { name: '发送', exact: true }).click()
      await transcript.getByText('合成输出已开始', { exact: true }).waitFor({ timeout: 10000 })
      assert.equal(await transcript.getByText('此前输出', { exact: true }).count(), 1)
      assert.equal(await transcript.getByText(prompt, { exact: true }).count(), 1)
      await page.locator('.composer-stop').waitFor()
      await finish?.()
      await page.clock.setFixedTime(new Date(Date.now() + 45_000))
      await transcript.evaluate((node) => (node.scrollTop = 100))
      await page.locator('.transcript:not(.follow-latest)').waitFor()
      const scrollTop = await transcript.evaluate((node) => node.scrollTop)

      continueReply = true
      await transcript.getByText('合成输出仍在继续', { exact: true }).waitFor({ timeout: 6000 })
      assert.equal(catalogReads, 0)
      assert.equal(await transcript.getByText('此前输出', { exact: true }).count(), 1)
      assert.equal(await transcript.getByText(prompt, { exact: true }).count(), 1)
      assert.equal(await page.getByText(/历史尚未同步/).count(), 0)
      showEcho = true
      await transcript.getByText('合成输出已补齐', { exact: true }).waitFor({ timeout: 6000 })
      await transcript.locator('[data-message-key]').getByText(prompt, { exact: true }).waitFor()
      assert.equal(await transcript.getByText(prompt, { exact: true }).count(), 1)
      assert.ok(
        (await transcript.innerText()).indexOf(prompt) <
          (await transcript.innerText()).indexOf('合成输出已补齐'),
      )
      assert.ok(Math.abs((await transcript.evaluate((node) => node.scrollTop)) - scrollTop) < 3)
      assert.ok(readsAfterSend >= 3 && readsAfterSend <= 5)
      assert.equal(commandWrites.length, 1)
      assert.equal(await page.getByText(/历史尚未同步/).count(), 0)
    } finally {
      releaseCatalog()
    }
  })
}

test('chat: confirmed messages and late replies synchronize without reloading the catalog', () =>
  checkLateReply(false))
test('chat: an overlapping startup refresh keeps messages and does not trigger another catalog read', () =>
  checkLateReply(true))

test('chat: stop confirmation stays in the viewport and applies only to the original turn', async () => {
  await loggedIn(async ({ page, sessionRow, a, versions, publish, commandWrites }) => {
    a.status = 'active'
    a.activeTurnId = 'initial-turn'
    await page.locator('.rail-footer .rail-theme-picker select').selectOption('system')
    await sessionRow('项目 A').click()
    const stop = page.getByRole('button', { name: '■ 停止', exact: true })
    const dialog = page.getByRole('dialog', { name: '停止当前任务？', exact: true })
    const cancel = dialog.getByRole('button', { name: '取消', exact: true })
    const confirm = dialog.getByRole('button', { name: '确认停止', exact: true })
    const height = 800
    for (const width of [1280, 850, 390, 320]) {
      await page.setViewportSize({ width, height })
      for (const colorScheme of ['light', 'dark']) {
        await page.emulateMedia({ colorScheme })
        await page.waitForFunction((theme) => document.documentElement.dataset.theme === theme, colorScheme)
        await stop.waitFor()
        const paste = page.locator('.composer-bottom .paste-button')
        const palette = (locator) =>
          locator.evaluate((button) => {
            const style = getComputedStyle(button)
            return [
              style.backgroundColor,
              style.color,
              style.borderTopColor,
              style.fontWeight,
              style.textDecorationLine,
            ]
          })
        await page.mouse.move(0, 0)
        const secondary = await palette(paste)
        assert.deepEqual(await palette(stop), secondary)
        assert.notEqual(secondary[0], (await palette(page.locator('.composer-send-group .send')))[0])
        await paste.hover()
        const hover = await palette(paste)
        await stop.hover()
        assert.deepEqual(await palette(stop), hover)
      }
      await stop.click()
      await dialog.getByText(/项目 A/).waitFor()
      const bounds = await dialog.boundingBox()
      assert.ok(bounds && bounds.x >= 0 && bounds.x + bounds.width <= width)
      assert.ok(bounds.y > 0 && bounds.y + bounds.height <= height)
      if (width > 760) {
        assert.ok(Math.abs(bounds.y + bounds.height / 2 - height / 2) < 2)
      } else {
        assert.ok(height - bounds.y - bounds.height < 24)
      }
      await dialog.locator('button:focus').filter({ hasText: '取消' }).waitFor()
      await page.keyboard.press('Shift+Tab')
      assert.ok(await confirm.evaluate((button) => button === document.activeElement))
      await page.keyboard.press('Escape')
      await dialog.waitFor({ state: 'detached' })
      await page.locator('.composer-stop:focus').waitFor()
      assert.equal(commandWrites.length, 0)
    }

    await stop.press('Escape')
    await cancel.click()
    await dialog.waitFor({ state: 'detached' })
    assert.equal(commandWrites.length, 0)
    await stop.click()
    await dialog.waitFor()

    const replacementRead = page.waitForResponse(async (response) => {
      if (!new URL(response.url()).pathname.endsWith('/east/threads/shared/control') || !response.ok())
        return false
      return (await response.json()).thread?.activeTurnId === 'replacement-turn'
    })
    a.activeTurnId = 'replacement-turn'
    await confirm.click()
    await replacementRead
    await dialog.waitFor({ state: 'detached' })
    await page.locator('.composer-stop:enabled').waitFor()
    assert.equal(commandWrites.length, 0)

    await stop.click()
    await dialog.waitFor()
    versions.east.epoch = 'replacement-connection'
    publish()
    await dialog.waitFor({ state: 'detached' })
    assert.equal(commandWrites.length, 0)
  })
})

test('delivery: keep the exact sent image during read failure, drop it on session switch, retry a busy image GET', async () => {
  await loggedIn(async ({ page, sessionRow, commandWrites, updateAttention }) => {
    updateAttention(false)
    page.setDefaultTimeout(10000)
    const open = (title) => sessionRow(title).locator('.thread-row').click()
    await open('项目 A')
    await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
    const picker = page.waitForEvent('filechooser')
    await page.getByRole('button', { name: '添加附件', exact: true }).click()
    await (
      await picker
    ).setFiles({
      name: 'fixture.png',
      mimeType: 'image/png',
      buffer: Buffer.from(
        'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGP4//8/AAX+Av4N70a4AAAAAElFTkSuQmCC',
        'base64',
      ),
    })
    await page.getByRole('button', { name: '预览图片 1', exact: true }).waitFor()
    await page.getByLabel('会话消息输入').fill('合成新发图片')
    const path = '**/targets/east/threads/shared/items/sent-*'
    let reads = 0
    await page.route(path, (route) => {
      const url = new URL(route.request().url())
      assert.equal(url.searchParams.get('images'), 'true')
      assert.equal(url.searchParams.get('turnId'), 'turn')
      reads++
      if (reads === 1) return route.fulfill({ status: 503, json: { code: 'TARGET_READ_UNAVAILABLE' } })
      if (reads === 2)
        return route.fulfill({ json: { images: [null], text: '', nextOffset: null, totalLength: 0 } })
      if (reads === 3)
        return route.fulfill({ status: 429, headers: { 'Retry-After': '1' }, json: { detail: 'busy' } })
      return route.fallback()
    })
    const failed = page.waitForResponse(path)
    await page.locator('button.send').click()
    assert.equal((await failed).status(), 503)
    const native = page.locator('.message.user[data-message-key]').filter({ hasText: '合成新发图片' })
    await native.waitFor()
    const image = native.getByRole('img', { name: '会话图片' })
    const retry = native.getByRole('button', { name: '图片暂不可用 · 重试' })
    await image.waitFor()
    await page.evaluate(
      () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))),
    )
    assert.equal(await image.getAttribute('src'), commandWrites[0].body.images[0])
    assert.equal(await retry.count(), 0)
    assert.equal(await native.count(), 1)
    await open('辅助项目')
    await page.getByRole('heading', { name: '辅助项目', exact: true }).waitFor()
    await open('项目 A')
    await retry.waitFor()
    assert.equal(await image.count(), 0)
    await retry.click()
    await image.waitFor()
    assert.match(await image.getAttribute('src'), /^data:image\/jpeg;base64,/)
    assert.equal(reads, 4)
    assert.equal(commandWrites.length, 1)
  })
})
