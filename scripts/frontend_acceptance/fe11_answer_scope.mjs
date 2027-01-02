// Exercise the account signal independently from the epoch. The Python
// transport usually advances both, but the UI can receive H070 and a
// preference/configuration change in either order.
import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../../frontend/tests/workspace/fixture.mjs'
import { loginWorkspace } from '../../frontend/tests/workspace/login.mjs'

const text = '旧问题的合成文字'
const answer = () => ({
  key: 'same-request',
  contextVersion: 'a'.repeat(64),
  method: 'item/tool/requestUserInput',
  title: '待确认问题',
  blocking: true,
  submitted: false,
  questions: [
    { id: 'note', header: '说明', question: '先做哪一项？', isOther: true, options: [{ label: '甲' }] },
    { id: 'next', header: '补充', question: '其他说明' },
  ],
  options: [],
})

async function check(ctx, binding, inline) {
  const { page, a, sessionRow, controls, versions, preferences, targets } = ctx
  page.setDefaultTimeout(9000)
  ctx.updateAttention(false, undefined, false)
  const question = answer()
  controls.windowFixtures = { east: [question], west: [] }
  Object.assign(a, {
    needsAttention: true,
    blockingAttention: true,
    pendingKeys: [question.key],
    pendingCount: 1,
  })
  const east = targets.find((row) => row.id === 'east')
  const epoch = versions.east.epoch
  const bound = () =>
    page.waitForFunction(
      ({ account, revision }) => {
        const row = history.state?.codexRcOpenSession
        return row?.target === 'east' && row.account === account && row.revision === revision
      },
      { account: preferences.east.scope, revision: east.configRevision },
    )
  await page.clock.install()
  await loginWorkspace(ctx)
  await sessionRow(a.title).locator('.thread-row').click()
  await bound()
  const panel = page.locator(inline ? '.inline-interaction' : '.interaction-window-stack')
  const field = panel.locator('.request-card .question input').first()
  const restore = panel.getByRole('button', { name: '找回之前的答案', exact: true })
  async function open() {
    if (!inline && !(await field.isVisible())) await panel.locator('.interaction-banner-main').click()
    await field.waitFor()
  }
  await open()
  await field.fill(text)
  assert.equal(await field.inputValue(), text)
  await page.clock.pauseAt((await page.evaluate(() => Date.now())) + 1000)
  if (binding === 'account') {
    preferences.east.scope = 'd'.repeat(64)
    versions.east.preferencesRevision = 1
  } else if (binding === 'configuration') east.configRevision++
  versions.east.revision++
  const read = page.waitForResponse(
    binding === 'account' ? '**/targets/east/preferences' : '**/api/v2/targets',
  )
  ctx.publish()
  const [response] = await Promise.all([read, page.clock.runFor(7000)])
  assert.ok(response.ok())
  await bound()
  await page.clock.runFor(1000)
  const signed = 'c'.repeat(64)
  question.contextVersion = signed
  versions.east.revision++
  const updated = page.waitForResponse(
    async (r) =>
      r.url().endsWith('/targets/east/threads/shared/interactions') &&
      (await r.json()).pending?.[0]?.contextVersion === signed,
  )
  ctx.publish()
  await page.clock.runFor(3000)
  const fresh = await (await updated).json()
  assert.equal(fresh.epoch, epoch)
  assert.equal(fresh.pending[0].key, question.key)
  await page.clock.runFor(100)
  await open()
  await page.waitForFunction(
    (selector) => document.querySelector(selector + '.request-card .question input')?.value === '',
    inline ? '.inline-interaction ' : '.interaction-window-stack ',
  )
  assert.equal(await restore.count(), Number(binding === 'same'))
  if (binding === 'same') {
    await restore.click()
    assert.equal(await field.inputValue(), text)
  }
  assert.deepEqual([ctx.windowWrites, ctx.interactionWrites, ctx.commandWrites], [[], [], []])
}

for (const inline of [true, false])
  for (const binding of ['account', 'configuration', 'same']) {
    test((inline ? 'W18-424' : 'W18-407') + ' W18-736 answer after a new version · ' + binding, () =>
      withWorkspaceFixture((ctx) => check(ctx, binding, inline), {
        personal: { revision: 1, settings: { autoInteractionPopup: !inline } },
      }),
    )
  }
