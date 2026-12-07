// Small independently runnable browser regressions. Each test starts a fresh
// synthetic account/browser/HTTP server; the full journey retains deeper,
// deliberately stateful coverage (including all operation reconciliation).
import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './workspace/fixture.mjs'
import { loginWorkspace } from './workspace/login.mjs'

async function loggedIn(run) {
  await withWorkspaceFixture(async (context) => {
    await loginWorkspace(context)
    await run(context)
    assert.equal(context.controls.mostSockets, 1)
  })
}

test('catalog: active rows and paginated saved rows remain distinct', async () => {
  await loggedIn(async ({ page, sessionRow, lifecycleWrites, deviceFilter }) => {
    await page.getByRole('button', { name: /加载更多会话/ }).click()
    await sessionRow('历史项目').waitFor()
    await sessionRow('历史项目').locator('.avatar-status.cold').waitFor()
    await page.getByRole('button', { name: /^活跃会话(?: \d+\+?)?$/ }).click()
    await sessionRow('历史项目').waitFor({ state: 'detached' })
    await sessionRow('项目 A').waitFor()
    await sessionRow('项目 B').waitFor()
    await deviceFilter.selectOption('east')
    await sessionRow('项目 B').waitFor({ state: 'detached' })
    assert.equal(lifecycleWrites.length, 0)
  })
})

test('chat: same native thread ID is scoped to the selected environment', async () => {
  await loggedIn(async ({ page, sessionRow, reads, commandWrites }) => {
    await sessionRow('项目 A').locator('.thread-row').click()
    await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
    await sessionRow('项目 B').locator('.thread-row').click()
    await page.getByText('项目 B 最近消息', { exact: true }).waitFor()
    assert.equal(await page.getByText('项目 A 最近消息', { exact: true }).count(), 0)
    assert.ok(reads.some((path) => path.includes('/targets/east/threads/shared/transcript')))
    assert.ok(reads.some((path) => path.includes('/targets/west/threads/shared/transcript')))
    assert.equal(commandWrites.length, 0)
  })
})

test('preferences: pin applies only to the chosen target', async () => {
  await loggedIn(async ({ sessionRow, managePreference, preferences, lifecycleWrites, a }) => {
    await managePreference('项目 A', 'east', '置顶会话')
    await sessionRow('项目 A').getByTitle('已置顶').waitFor()
    assert.deepEqual(preferences.east.data.pins, [a.id])
    assert.deepEqual(preferences.west.data.pins, [])
    assert.equal(lifecycleWrites.length, 0)
  })
})

test('lifecycle: historical preview never resumes until an explicit click', async () => {
  await loggedIn(async ({ page, sessionRow, lifecycleWrites }) => {
    await page.getByRole('button', { name: /加载更多会话/ }).click()
    await sessionRow('历史项目').locator('.thread-row').click()
    await page.getByRole('heading', { name: '历史项目', exact: true }).waitFor()
    const resume = page.getByRole('button', { name: '恢复会话', exact: true })
    await resume.waitFor()
    assert.equal(lifecycleWrites.length, 0)
    await resume.click()
    await resume.waitFor({ state: 'detached' })
    assert.equal(lifecycleWrites.length, 1)
    assert.ok(lifecycleWrites[0].path.endsWith('/targets/west/threads/older-id/resume'))
  })
})

test('interactions: dismissing a banner is not approval or resolution', async () => {
  await loggedIn(async ({ page, sessionRow, interactionWrites, updateAttention }) => {
    const banner = page.getByRole('region', { name: '待处理交互', exact: true })
    await banner.getByRole('button', { name: '同意本次', exact: true }).waitFor()
    await banner.getByRole('button', { name: '关闭待处理交互', exact: true }).click()
    await banner.waitFor({ state: 'detached' })
    await sessionRow('项目 B').locator('.red-dot').waitFor()
    assert.equal(interactionWrites.length, 0)
    updateAttention(false)
    await sessionRow('项目 B').locator('.red-dot').waitFor({ state: 'detached' })
    assert.equal(interactionWrites.length, 0)
  })
})

test('accounts and devices: a fresh identity receives no previous session or prompt data', async () => {
  await loggedIn(async ({ page, controls, enrollmentAttempts, environmentWrites }) => {
    await page.getByRole('button', { name: '用户账户菜单', exact: true }).click()
    await page.getByRole('menuitem', { name: '退出登录', exact: true }).click()
    await page.getByRole('heading', { name: '登录工作台' }).waitFor()
    controls.secondAccount = true
    await page.getByLabel('用户名', { exact: true }).fill('fixture')
    await page.getByLabel('密码', { exact: true }).fill('synthetic-fixture')
    await page.getByRole('button', { name: '登录', exact: true }).click()
    await page.getByText('尚未登记运行环境', { exact: true }).waitFor()
    assert.equal(await page.locator('.thread-entry').count(), 0)
    await page.getByRole('button', { name: '常用提示词', exact: true }).click()
    const prompts = page.getByRole('dialog', { name: '常用提示词', exact: true })
    await prompts.getByRole('button', { name: '另一账号收藏', exact: true }).waitFor()
    assert.equal(await prompts.getByRole('button', { name: '账号收藏', exact: true }).count(), 0)
    assert.equal(enrollmentAttempts.length, 0)
    assert.equal(environmentWrites.length, 0)
  })
})

test('registration: public registration does not provision any environment', async () => {
  await withWorkspaceFixture(
    async ({ page, origin, recoveryCode, enrollmentAttempts, environmentWrites }) => {
      await page.goto(origin + '/central/?register=1')
      await page.getByRole('heading', { name: '注册普通账号', exact: true }).waitFor()
      await page.getByLabel('用户名', { exact: true }).fill('fixture-public')
      await page.getByLabel('新密码', { exact: true }).fill('synthetic-public-password')
      await page.getByLabel('确认新密码', { exact: true }).fill('synthetic-public-password')
      await page.getByRole('button', { name: '创建账号', exact: true }).click()
      await page.getByText('账号已创建。请保存这组单次恢复码，它只显示这一次。').waitFor()
      assert.equal(await page.getByLabel('恢复码', { exact: true }).inputValue(), recoveryCode)
      assert.equal(enrollmentAttempts.length, 0)
      assert.equal(environmentWrites.length, 0)
    },
  )
})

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
