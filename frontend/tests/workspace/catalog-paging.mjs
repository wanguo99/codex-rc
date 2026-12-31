import assert from 'node:assert/strict'
import test from 'node:test'
import { loggedIn } from './logged-in.mjs'

test('catalog: refresh preserves a single explicitly requested continuation', async () => {
  await loggedIn(
    async ({ page, sessionRow, controls, versions, publish, lifecycleWrites, commandWrites }) => {
      let firstStarted, releaseFirst
      const started = new Promise((resolve) => {
        firstStarted = resolve
      })
      const held = new Promise((resolve) => {
        releaseFirst = resolve
      })
      let attempts = 0
      controls.historyContinuationHook = async () => {
        attempts++
        if (attempts !== 1) return true
        firstStarted()
        await held
        return false
      }
      try {
        await page.getByRole('button', { name: /加载更多会话/ }).click()
        let timeout
        try {
          await Promise.race([
            started,
            new Promise((_, reject) => {
              timeout = setTimeout(() => reject(new Error('Continuation did not start')), 12000)
            }),
          ])
        } finally {
          clearTimeout(timeout)
        }
        versions.west.revision++
        publish()
        await sessionRow('历史项目').waitFor()
        assert.equal(attempts, 2)
        assert.equal(lifecycleWrites.length, 0)
        assert.equal(commandWrites.length, 0)
      } finally {
        releaseFirst()
        controls.historyContinuationHook = undefined
      }
    },
  )
})

test('catalog: sustained updates coalesce full refreshes while a new approval still appears', async (t) => {
  await loggedIn(
    async ({ page, reads, versions, publish, updateAttention, interactionWrites, sessionRow, api }) => {
      await sessionRow('项目 A').click()
      await page.getByLabel('会话消息输入').waitFor()
      updateAttention(false)
      const approval = page.getByRole('button', { name: '同意本次', exact: true })
      await approval.waitFor({ state: 'detached' })
      const offset = reads.length
      updateAttention(true, 'burst-approval')
      await Promise.all([
        approval.waitFor({ timeout: 2500 }),
        (async () => {
          for (let i = 0; i < 32; i++) {
            versions.east.revision++
            versions.west.revision++
            publish()
            await page.waitForTimeout(125)
          }
        })(),
      ])
      const burst = reads.slice(offset)
      const environmentLists = burst.filter((path) => path === api + '/targets').length
      const pendingReads = burst.filter((path) => path.endsWith('/pending')).length
      t.diagnostic(
        `${environmentLists} environment lists, ${pendingReads} pending reads, ${burst.length} total reads`,
      )
      assert.ok(
        environmentLists <= 6 && pendingReads <= 20 && burst.length <= 40,
        `Burst made ${environmentLists} environment lists and ${pendingReads} pending reads (${burst.length} total)`,
      )
      assert.equal(interactionWrites.length, 0)
    },
  )
})

test('INT-003: a timed out page can retry the same cursor, a delayed success never duplicates rows', () =>
  loggedIn(async ({ page, controls, sessionRow, commandWrites }) => {
    // Let the initial subscription publish before testing a stalled read.
    // The separate refresh test above deliberately interrupts it.
    await page.waitForLoadState('networkidle')
    const held = Promise.withResolvers()
    let attempts = 0
    controls.historyContinuationHook = async () => {
      if (++attempts === 1) await held.promise
      return true
    }
    try {
      await page.getByRole('button', { name: /加载更多会话/ }).click()
      const alert = page.getByText('会话加载超时，请重试', { exact: true })
      await alert.waitFor({ timeout: 16000 })
      await sessionRow('项目 A').waitFor()
      assert.equal(attempts, 1)
      await page.getByRole('button', { name: /重试.*加载更多会话/ }).click()
      await sessionRow('历史项目').waitFor()
      held.resolve()
      await alert.waitFor({ state: 'detached' })
      assert.equal(await sessionRow('历史项目').count(), 1)
      assert.equal(attempts, 2)
      assert.equal(commandWrites.length, 0)
    } finally {
      held.resolve()
      controls.historyContinuationHook = undefined
    }
  }))

test('INT-003: keep existing rows after an unavailable target and clear the error on manual retry', () =>
  loggedIn(async ({ page, sessionRow }) => {
    await page.waitForLoadState('networkidle')
    const cursors = []
    await page.route('**/west/threads?*', (route) => {
      const cursor = new URL(route.request().url()).searchParams.get('cursor')
      // A passive first-page refresh has no cursor. Only interrupt continuations.
      if (cursor === null) return route.fallback()
      cursors.push(cursor)
      if (cursors.length > 1) return route.fallback()
      return route.fulfill({
        status: 503,
        json: { code: 'TARGET_READ_UNAVAILABLE', detail: '目录暂时不可用' },
      })
    })
    await page.getByRole('button', { name: /加载更多会话/ }).click()
    const retry = page.getByRole('button', { name: /重试加载更多会话/ })
    await retry.waitFor({ timeout: 4000 })
    await sessionRow('项目 A').waitFor()
    assert.deepEqual(cursors, ['older'])
    await retry.click()
    await sessionRow('历史项目').waitFor()
    await retry.waitFor({ state: 'detached' })
    assert.deepEqual(cursors, ['older', 'older'])
  }))

test('INT-036: both model pickers reject an empty id and show the valid id for a blank name', () =>
  loggedIn(async ({ page, sessionRow, settingsWrites }) => {
    await page.route(/\/models(\?|$)/, (route) =>
      route.fulfill({
        json: {
          available: true,
          items: [{}, { model: '' }, { model: '  ' }, { model: 'usable', displayName: '   ' }],
        },
      }),
    )
    async function verify(list) {
      await list.locator('option[value="usable"]').waitFor({ state: 'attached' })
      assert.equal(await list.locator('option[value="usable"]').innerText(), 'usable')
      assert.equal(await list.locator('option[value="  "]').count(), 0)
    }
    await page.getByRole('button', { name: '新建会话', exact: true }).click()
    await page.getByLabel('新建会话连接').selectOption('west')
    await verify(page.getByLabel('初始模型'))
    await page.keyboard.press('Escape')
    await sessionRow('项目 A').click()
    await page.getByRole('button', { name: /^模型与权限：.+/ }).click()
    await verify(page.getByRole('dialog', { name: '模型与权限设置' }).locator('select').first())
    assert.equal(settingsWrites.length, 0)
  }))
