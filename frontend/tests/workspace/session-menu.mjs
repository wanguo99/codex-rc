import test from 'node:test'
import assert from 'node:assert/strict'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'
import { engine } from '../fixture-browser.mjs'
import { swipe, touchDrag } from './touch.mjs'
import {
  assertMobileMenuPosition,
  commonSessionActions,
  openSessionMenu,
  sessionActionList,
} from '../session-inspection.mjs'

const defaults = ['plan', 'goal', 'children', 'copyResume']
const available = ['pin', 'rename', 'mute', 'copyId', 'search', 'details', ...defaults, 'delete']
const mobile = { hasTouch: true, viewport: { width: 390, height: 844 } }
const button = (root, name) => root.getByRole('button', { name, exact: true })
const order = (root) =>
  root.locator('[data-action]').evaluateAll((nodes) => nodes.map((n) => n.dataset.action))
const editor = (menu) => menu.locator('.session-menu-editor')
async function setup(ctx) {
  const { page, sessionRow } = ctx
  page.setDefaultTimeout(6000)
  ctx.updateAttention(false, undefined, false)
  await loginWorkspace(ctx)
  await sessionRow('项目 A').locator('.thread-row').click()
  await page.getByLabel('会话消息输入').fill('保留本地草稿')
  return openSessionMenu(page)
}

async function assertReachable(buttons) {
  const missed = await buttons.evaluateAll((nodes) =>
    nodes
      .filter((node) => {
        const r = node.getBoundingClientRect()
        return (
          r.height < 44 || !node.contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2))
        )
      })
      .map((node) => node.dataset.action),
  )
  assert.deepEqual(missed, [])
}

test('session menu: mobile fills the viewport and exposes every available action above reachable shortcuts', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page } = ctx
    const menu = await setup(ctx)
    const upper = sessionActionList(menu)
    const lower = commonSessionActions(menu)
    for (const [width, height] of [
      [390, 844],
      [320, 568],
      [568, 320],
      [844, 390],
      [375, 667],
      [375, 812],
      [412, 915],
    ]) {
      await page.setViewportSize({ width, height })
      await assertMobileMenuPosition(menu)
      assert.deepEqual(await order(upper), available)
      assert.deepEqual(await order(lower), defaults)
      if (height >= 812) await assertReachable(upper.locator('[data-action]'))
      const grid = lower.locator('.menu-grid')
      const box = await grid.boundingBox()
      const last = button(upper, '永久删除')
      await last.scrollIntoViewIfNeeded()
      await assertReachable(last)
      if (width > height) {
        await button(lower, '复制终端恢复命令').scrollIntoViewIfNeeded()
        await assertReachable(button(lower, '复制终端恢复命令'))
      } else {
        assert.ok(Math.abs((await grid.boundingBox()).y - box.y) <= 2)
        assert.ok(box.y >= height / 2 && box.y + box.height <= height, JSON.stringify({ height, box }))
        await assertReachable(lower.locator('[data-action]'))
      }
      await assertMobileMenuPosition(menu)
      // A short viewport should scroll the upper list, not squeeze the
      // second line of a long label out of its button.
      const clipped = await menu.locator('button[data-action]').evaluateAll((buttons) => {
        const sizes = buttons.map((el) => parseFloat(getComputedStyle(el).fontSize))
        const errors = []
        for (const scale of [1.25, 1.5]) {
          buttons.forEach((el, i) => (el.style.fontSize = sizes[i] * scale + 'px'))
          for (const el of buttons) {
            if (el.scrollWidth > el.clientWidth + 1 || el.scrollHeight > el.clientHeight + 1)
              errors.push([el.dataset.action, scale])
          }
        }
        buttons.forEach((el) => el.style.removeProperty('font-size'))
        return errors
      })
      assert.deepEqual(clipped, [], JSON.stringify({ width, height, clipped }))
    }
    assert.deepEqual(ctx.lifecycleWrites, [])
  }, mobile))

test('session menu: a short landscape screen keeps both long lists reachable below a long directory', () =>
  withWorkspaceFixture(
    async (ctx) => {
      ctx.a.cwd = '/fixture/' + 'project/'.repeat(36)
      const menu = await setup(ctx)
      await assertMobileMenuPosition(menu)
      for (const section of [sessionActionList(menu), commonSessionActions(menu)]) {
        assert.deepEqual(await order(section), available)
        assert.ok((await section.locator('.menu-grid').boundingBox()).height >= 44)
        for (const action of ['置顶会话', '永久删除']) {
          const target = button(section, action)
          await target.scrollIntoViewIfNeeded()
          await assertReachable(target)
        }
      }
      await assertMobileMenuPosition(menu)
      assert.deepEqual(ctx.lifecycleWrites, [])
    },
    {
      hasTouch: true,
      viewport: { width: 568, height: 320 },
      personal: { revision: 3, settings: { sessionMenuActions: [...available, 'unarchive'] } },
    },
  ))

async function drag(page, from, to) {
  await from.scrollIntoViewIfNeeded()
  const start = await from.boundingBox()
  const end = await to.boundingBox()
  const x = start.x + start.width / 2
  const y = start.y + start.height / 2
  const finish = end.y + end.height / 2
  if (engine === 'chromium') {
    await (
      await touchDrag(page)
    )(from, x, 0, finish - y)
  } else {
    await page.mouse.move(x, y)
    await page.mouse.down()
    await page.mouse.move(x, finish, { steps: 6 })
    await page.mouse.up()
  }
}

test('session menu: independently drag and save both lists, cancel edits and keep unavailable shortcuts', async () => {
  const personal = { revision: 2, settings: { mutedSessions: [{ target: 'west', threadId: 'shared' }] } }
  await withWorkspaceFixture(
    async (ctx) => {
      const { page } = ctx
      const menu = await setup(ctx)
      const area = editor(menu)
      await button(menu, '排序全部操作').click()
      await area.waitFor()
      await assertMobileMenuPosition(menu)
      const all = await order(area)
      assert.equal(all.length, 12)
      assert.equal(await area.getByRole('button', { name: /移除|添加/ }).count(), 0)
      await drag(page, button(area, '排序置顶会话'), button(area, '排序会话勿扰'))
      const expected = ['rename', 'mute', 'pin', ...all.slice(3)]
      await swipe(menu.locator('.dialog-header'), 70, 180)
      await page.locator('.workspace[data-swipe]').waitFor({ state: 'detached' })
      assert.deepEqual(await order(area), expected)
      await button(area, '保存').click()
      await area.waitFor({ state: 'hidden' })
      assert.deepEqual(personal.settings.sessionMenuOrder, expected)
      const visible = expected.filter((id) => id !== 'unarchive')
      assert.deepEqual(await order(sessionActionList(menu)), visible)
      await button(menu, '编辑常用操作').click()
      await button(area, '添加恢复归档').click()
      await button(area, '添加查找消息').click()
      await button(area, '移除复制终端恢复命令').click()
      await drag(page, button(area, '排序工作计划'), button(area, '排序子智能体'))
      await button(area, '排序任务目标').press('ArrowDown')
      const custom = ['children', 'goal', 'plan', 'unarchive', 'search']
      assert.deepEqual(await order(area), custom)
      await button(area, '保存').click()
      await area.waitFor({ state: 'hidden' })
      assert.deepEqual(
        await order(commonSessionActions(menu)),
        custom.filter((x) => x !== 'unarchive'),
      )
      assert.deepEqual(personal.settings.sessionMenuActions, custom)
      assert.deepEqual(personal.settings.sessionMenuOrder, expected)
      assert.deepEqual(personal.settings.mutedSessions, [{ target: 'west', threadId: 'shared' }])
      await button(menu, '排序全部操作').click()
      await button(area, '恢复默认').click()
      assert.deepEqual(await order(area), all)
      await button(area, '取消').click()
      await button(menu, '关闭会话管理').click()
      assert.equal(await page.getByLabel('会话消息输入').inputValue(), '保留本地草稿')
      await openSessionMenu(page)
      assert.deepEqual(await order(sessionActionList(menu)), visible)
      await button(menu, '编辑常用操作').click()
      await area.waitFor()
      assert.deepEqual(await order(area), custom)
      await button(area, '恢复默认').click()
      await button(area, '取消').click()
      assert.equal(personal.revision, 4)
      assert.deepEqual(ctx.lifecycleWrites, [])
      assert.deepEqual(ctx.commandWrites, [])
    },
    { ...mobile, personal },
  )
})

test('session menu: empty favorites persist and the narrow editor keeps the last row above save', async () => {
  const personal = { revision: 0, settings: null }
  await withWorkspaceFixture(
    async (ctx) => {
      const menu = await setup(ctx)
      const area = editor(menu)
      await button(menu, '编辑常用操作').click()
      const body = menu.locator('.session-menu-body')
      await area.locator('ol > li').last().waitFor()
      await body.evaluate((e) => (e.scrollTop = e.scrollHeight))
      const last = await area.locator('li').last().boundingBox()
      assert.ok(last.y + last.height <= (await area.locator('footer').boundingBox()).y + 1)
      for (const action of ['复制终端恢复命令', '任务目标', '子智能体', '工作计划'])
        await button(area, '移除' + action).tap()
      await button(area, '保存').tap()
      await commonSessionActions(menu).getByText('点「编辑」添加常用操作。').waitFor()
      assert.deepEqual(personal.settings.sessionMenuActions, [])
      await button(menu, '编辑常用操作').tap()
      await button(area, '恢复默认').tap()
      await button(area, '保存').tap()
      await area.waitFor({ state: 'hidden' })
      assert.deepEqual(await order(commonSessionActions(menu)), defaults)
      assert.deepEqual(personal.settings.sessionMenuActions, defaults)
    },
    { hasTouch: true, viewport: { width: 320, height: 568 }, personal },
  )
})
test('session menu: matching edits from another device are accepted without a second write', async () => {
  const personal = { revision: 2, settings: { sessionMenuActions: [...defaults] } }
  await withWorkspaceFixture(
    async (ctx) => {
      const menu = await setup(ctx)
      const area = editor(menu)
      await button(menu, '编辑常用操作').tap()
      await button(area, '添加查找消息').tap()
      personal.revision++
      personal.settings.sessionMenuActions.push('search')
      const read = ctx.page.waitForResponse('**/api/v2/appearance')
      await ctx.page.evaluate(() => window.dispatchEvent(new Event('focus')))
      await read
      await button(area, '保存').tap()
      await area.waitFor({ state: 'hidden', timeout: 3000 })
      assert.equal(personal.revision, 3)
      assert.deepEqual(await order(commonSessionActions(menu)), [...defaults, 'search'])
    },
    { ...mobile, personal },
  )
})
