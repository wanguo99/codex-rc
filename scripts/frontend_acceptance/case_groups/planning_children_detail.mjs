import { check } from './check.mjs'

const button = (p, name) => p.getByRole('button', { name, exact: true })
const historyOpen = (panel) => panel.locator('details').evaluate((e) => e.open)
const line = (panel, text) => panel.getByText(text, { exact: true })
const expiring = '历史记录 · 1'
const previous = '加载更早消息'
const back = '返回子智能体'
export async function unavailable(panel) {
  const id = 'W19-077'
  check(
    id,
    [
      await line(panel, '当前后台无法提供子智能体信息。').isVisible(),
      await panel.getByText(/暂无子智能体/).count(),
      await panel.locator('article').count(),
    ],
    [true, 0, 0],
  )
}
export async function empty(panel) {
  const id = 'W19-078'
  check(
    id,
    [
      await line(panel, '暂无子智能体。分派任务后可查看状态和只读对话。').isVisible(),
      await panel.getByText(/当前后台无法提供/).count(),
      await button(panel, '刷新').isEnabled(),
    ],
    [true, 0, true],
  )
}
export async function statuses(panel) {
  const id = 'W19-080'
  check(
    id,
    [
      await historyOpen(panel),
      await line(panel, expiring).isVisible(),
      await panel.getByRole('button', { name: /协作条目|其他条目|异常条目/ }).count(),
      await panel.getByRole('button', { name: /历史条目/ }).count(),
    ],
    [false, true, 3, 0],
  )
}
export async function toggle(p, action, entry, expanded) {
  const id = {
    click: ['W19-081', 'W19-085'],
    tap: [undefined, 'W19-086'],
    Enter: ['W19-083', 'W19-087'],
    Space: ['W19-084', 'W19-088'],
  }[action][expanded ? 0 : 1]
  if (!id) return
  check(
    id,
    [
      await p
        .locator('details:has(summary)')
        .first()
        .evaluate((e) => e.open),
      await entry.isVisible(),
      await p.evaluate(() => [window.reads, window.writes]),
    ],
    [expanded, expanded, [['children'], []]],
  )
}
export async function history(panel, reads) {
  const id = 'W19-095',
    truncated = 'W19-097'
  check(
    id,
    [
      await panel.locator('article strong').allTextContents(),
      await panel.locator('article .task-text').allTextContents(),
      await panel.locator('textarea,[contenteditable=true]').count(),
      reads,
    ],
    [
      ['用户', '协作者'],
      ['整理样本', '答复'],
      0,
      [
        ['child', null],
        ['child', null],
      ],
    ],
  )
  check(
    truncated,
    [
      await panel.locator('article').first().locator('small').count(),
      await panel.locator('article').last().locator('.task-text + small').textContent(),
    ],
    [0, '内容已截断'],
  )
}
export async function loop(panel, reads) {
  const id = 'W19-102'
  check(
    id,
    [
      await panel.getByText(/历史分页未推进/).isVisible(),
      await panel.locator('article').count(),
      await button(panel, previous).count(),
      reads.at(-1),
    ],
    [true, 0, 0, ['child', 'recent']],
  )
}
export async function cancel(p, row) {
  const id = 'W19-103'
  check(
    id,
    [
      await p.evaluate(() => window.reads),
      await row.isVisible(),
      await button(p, back).count(),
      await p.getByText('迟到答复').count(),
    ],
    [['list', 'pending', 'aborted'], true, 0, 0],
  )
}
const users = [
  ['idle', '空闲项', 'idle'],
  ['error', '异常项', 'systemError'],
  ['unknown', '未知项', null],
  ['future', '其他项', 'future'],
  ['active', '活跃项', 'active'],
]
function turn(id, text) {
  return { id, status: 'completed', items: [{ type: 'agentMessage', id, text }] }
}
export async function walk(workbench, fixture, openMenu, phone) {
  const sections = 'W19-074',
    initial = 'W19-080',
    refresh = 'W19-048',
    returned = 'W19-103',
    older = 'W19-099',
    temporary = 'W19-100',
    text = 'W19-095'
  const cases = {
    idle: 'W19-090',
    error: 'W19-091',
    unknown: 'W19-092',
    future: 'W19-093',
    active: 'W19-089',
  }
  const prefix = '/api/v2/targets/east/threads/shared/children/'
  const urls = []
  const item = (id, title, status) => ({ id, title, status })
  const agents = users.map(([id, title, status]) => item(id, title, status))
  const items = [item('past', '历史项', 'notLoaded'), ...agents]
  const latest = '最近正文\n**原样显示**'
  await workbench(
    async ({ page: p, open, versions, sections: requests, commandWrites, lifecycleWrites }) => {
      await open()
      const panel = await openMenu(p, '子智能体', 'tap')
      const summary = panel.locator('details summary')
      const rows = panel.getByRole('button', { name: /项/ })
      const child = (name) => panel.getByRole('button', { name: new RegExp(name) })
      const current = line(panel, '当前智能体 · 5')
      await current.waitFor()
      check(
        sections,
        [
          await rows.count(),
          await rows
            .first()
            .innerText()
            .then((s) => s.includes('活跃项')),
          await line(panel, '1 个活跃').isVisible(),
          await summary.innerText(),
          await line(panel, '仅显示首批可核验记录。').isVisible(),
          requests,
        ],
        [5, true, true, expiring, true, ['children']],
      )
      await summary.tap()
      await child('历史项').waitFor()
      for (const [id, title] of users) {
        const key = cases[id]
        await child(title).tap()
        const body = '只读 ' + title
        await line(panel, body).waitFor()
        check(
          key,
          [
            urls.at(-1),
            await line(panel, '只读对话').isVisible(),
            await panel.locator('article strong').first().innerText(),
            await panel.locator('textarea,[contenteditable=true]').count(),
            await p.locator('.chat-heading h2').innerText(),
            commandWrites,
            lifecycleWrites,
          ],
          [['GET', prefix + id + '/transcript', versions.east.epoch, null], true, title, 0, '项目 A', [], []],
        )
        if (id === 'active') {
          const buttonOlder = button(panel, previous)
          const alert = panel.getByRole('alert')
          const bodies = () => panel.locator('article .task-text').allTextContents()
          check(
            text,
            [await bodies(), await panel.locator('article b,article em,article strong strong').count()],
            [[body, latest], 0],
          )
          for (let attempt = 1; attempt <= 3; attempt++) {
            await buttonOlder.tap()
            await alert.waitFor()

            check(
              temporary,
              [urls.at(-1), await bodies(), await buttonOlder.isEnabled(), urls.length],
              [
                ['GET', prefix + 'active/transcript', versions.east.epoch, 'older'],
                [body, latest],
                true,
                users.length + attempt,
              ],
            )
          }
          await buttonOlder.tap()
          await line(panel, '更早正文').waitFor()
          check(
            older,
            [urls.at(-1), await bodies(), await buttonOlder.count(), await alert.count()],
            [
              ['GET', prefix + 'active/transcript', versions.east.epoch, 'older'],
              ['更早正文', body, latest],
              0,
              0,
            ],
          )
        }
        await button(panel, back).tap()
        await child('历史项').waitFor()
        check(
          returned,
          [await historyOpen(panel), requests, await panel.locator('article').count()],
          [true, ['children'], 0],
        )
      }
      await button(panel, '关闭子智能体').tap()
      await panel.waitFor({ state: 'detached' })
      await openMenu(p, '子智能体', 'tap')
      await current.waitFor()
      check(
        initial,
        [await historyOpen(panel), await child('历史项').count(), requests],
        [false, 0, ['children', 'children']],
      )
      agents.at(-1).status = 'notLoaded'
      await button(panel, '刷新').tap()
      await line(panel, '当前智能体 · 4').waitFor()
      check(
        refresh,
        [
          await summary.innerText(),
          await line(panel, '0 个活跃').isVisible(),
          await rows.count(),
          await historyOpen(panel),
          requests,
          commandWrites,
          lifecycleWrites,
        ],
        ['历史记录 · 2', true, 4, false, ['children', 'children', 'children'], [], []],
      )
    },
    phone,
    async (ctx) => {
      await fixture(ctx)
      ctx.details.children = { items, more: true }
      let attempt = 0
      await ctx.page.route('**/targets/east/threads/shared/children/*/transcript*', (route) => {
        const req = route.request(),
          url = new URL(req.url()),
          id = url.pathname.split('/').at(-2)
        const cursor = url.searchParams.get('cursor')
        urls.push([req.method(), url.pathname, url.searchParams.get('epoch'), cursor])
        if (cursor && ++attempt <= 3) {
          if (attempt === 1) return route.abort('failed')
          return route.fulfill({
            status: attempt === 2 ? 429 : 503,
            json: { detail: '临时失败', code: 'TARGET_READ_UNAVAILABLE' },
          })
        }
        const agent = agents.find((a) => a.id === id)
        const overlap = turn('seen', '只读 ' + agent.title)
        const turns = cursor ? [turn('older', '更早正文'), overlap] : [overlap]
        if (!cursor && id === 'active') turns.push(turn('recent', latest))
        return route.fulfill({
          json: {
            targetId: 'east',
            threadId: id,
            epoch: ctx.versions.east.epoch,
            nextCursor: !cursor && id === 'active' ? 'older' : null,
            turns,
          },
        })
      })
    },
  )
}
