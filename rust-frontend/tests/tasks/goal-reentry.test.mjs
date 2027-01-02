import assert from 'node:assert/strict'
import { test } from 'node:test'
import { panel } from './panel.mjs'
import { button, proposal } from './review/workspace.mjs'

const edited = '重接后才输入的合成修订'
const editor = (page) => page.getByRole('textbox', { name: '目标内容', exact: true })

async function checking(t) {
  const page = await panel(t)
  page.setDefaultTimeout(6000)
  await page.evaluate(async (proposal) => {
    const { props } = task
    await task.update({
      collaborationMode: 'plan',
      modeRevision: 'mode-a',
      proposalRevision: proposal.revision,
      goalRevision: 1,
    })
    props.catalogThread = { ...props.thread, attached: false }
    props.startPlan = async (revision, objective) => {
      task.writes.push({ revision, objective })
      task.live = props.thread
      props.mode = { ...props.mode, display: task.live, enabled: false, verifying: true }
      props.thread = props.catalogThread
      await new Promise((done) => {
        task.finish = done
      })
      throw new Error('已退出 Plan。会话状态或方案已变化，未创建目标。')
    }
    await task.resolve(task.reads.length - 1, { proposal })
  }, proposal)
  await button(page, '创建目标').click()
  await page.evaluate(() => task.resolve(task.reads.length - 1, { hasGoals: true, creationModes: true }))
  await editor(page).fill(edited)
  await button(page, '仅创建目标').click()
  await page.getByText('正在退出 Plan 并核对模式…', { exact: true }).waitFor()
  assert.equal(await editor(page).count(), 0)
  assert.equal(await button(page, '仅创建目标').count(), 0)
  assert.deepEqual(await page.evaluate(() => task.writes), [
    { revision: proposal.revision, objective: edited },
  ])
  return page
}

test('W19-282 same verified selection retains the edit while a pre-existing history row is temporarily visible', async (t) => {
  const page = await checking(t)
  assert.equal(await page.getByText('请先接入会话。', { exact: true }).count(), 0)
  await page.evaluate(async () => {
    task.props.thread = { ...task.live, goalRevision: 2, collaborationMode: 'default' }
    task.props.mode.verifying = false
    await window.Vue.nextTick()
    task.finish()
  })
  await page.getByRole('alert').waitFor()
  assert.equal(await editor(page).inputValue(), edited)
  assert.ok(await button(page, '仅创建目标').isDisabled())
  assert.deepEqual(await page.evaluate(() => [task.reads.length, task.writes.length]), [3, 1])
})

for (const reason of [
  'new history',
  'release pending',
  'different target',
  'different epoch',
  'identity lost',
  'permission lost',
  'selection lost',
  'read failed',
]) {
  test('W19-478/482 an edit cannot survive Plan readback with ' + reason, async (t) => {
    const page = await checking(t)
    await page.evaluate(async (reason) => {
      const { props } = task
      if (reason === 'new history') props.thread = { ...props.catalogThread }
      if (reason === 'release pending') props.thread.planReleasePending = true
      if (reason === 'different target') props.scope.target = 'other'
      if (reason === 'different epoch') props.scope.epoch = 'second'
      if (reason === 'identity lost') props.current = () => false
      if (reason === 'permission lost') props.writable = () => false
      if (reason === 'selection lost') props.mode.display = undefined
      if (reason === 'read failed') props.mode.verifying = false
      await window.Vue.nextTick()
    }, reason)
    await page.getByText('请先接入会话。', { exact: true }).waitFor({ timeout: 3000 })
    await page.evaluate(() => task.finish())
    await page.getByText('正在退出 Plan 并核对模式…', { exact: true }).waitFor({ state: 'detached' })
    await page.evaluate(async () => {
      // Even a reused panel and native ID must not carry a stale edit into a new scope.
      task.props.current = task.props.writable = () => true
      task.props.mode.verifying = false
      task.props.thread = { ...task.live, collaborationMode: 'default' }
      await window.Vue.nextTick()
      await task.resolve(task.reads.length - 1, { hasGoals: true, creationModes: true })
    })
    assert.equal(await editor(page).count(), 0)
    assert.equal(await page.getByText('之前编辑的目标草稿', { exact: true }).count(), 0)
    await button(page, '创建目标').click()
    assert.equal(await editor(page).inputValue(), '')
    assert.deepEqual(await page.evaluate(() => [task.reads.length, task.writes.length]), [4, 1])
  })
}
