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
