import { check } from './check.mjs'

const button = (p, name) => p.getByRole('button', { name, exact: true })
const exact = (p, text) => p.getByText(text, { exact: true })
const inspected = new WeakMap()
const panel = (p, name) => p.getByRole('dialog', { name, exact: true })
const prepared = '工作计划'
const focused = (l) => l.evaluate((e) => e === document.activeElement)
export function observe(p) {
  const requests = []
  inspected.set(p, requests)
  p.on('request', (r) => {
    const url = new URL(r.url())
    if (url.pathname.endsWith('/details')) requests.push([r.method(), url.searchParams.get('section')])
    if (url.pathname.endsWith('/plan-tool')) requests.push([r.method(), 'tool'])
  })
}
export async function children(p) {
  await panel(p, '子智能体')
    .getByText(/暂无子智能体/)
    .waitFor()
}
export async function goal(p, assets) {
  const id = 'W19-467'
  await button(panel(p, '任务目标'), '创建目标').waitFor()
  check(
    id,
    [
      inspected.get(p),
      assets,
      await p.getByText(/暂无子智能体/).count(),
      await panel(p, '任务目标').locator('.task-title p').innerText(),
    ],
    [
      [
        ['GET', 'children'],
        ['GET', 'goal'],
      ],
      ['TaskProgress'],
      0,
      '项目 A',
    ],
  )
}
export async function plan(p, assets) {
  const id = 'W19-468'
  const summary = p.locator('.plan-tool summary')
  check(
    id,
    [
      inspected.get(p),
      assets,
      await panel(p, prepared).locator('.task-title p').innerText(),
      await panel(p, '任务目标').count(),
    ],
    [
      [
        ['GET', 'children'],
        ['GET', 'goal'],
        ['GET', 'plan'],
      ],
      ['TaskProgress'],
      '项目 A',
      0,
    ],
  )
  check(
    id,
    [
      await summary.innerText(),
      await p.locator('.plan-tool').evaluate((e) => e.open),
      inspected.get(p).some((x) => x[1] === 'tool'),
    ],
    ['计划工具设置', false, false],
  )
}
function revision(n) {
  return String(n).repeat(64)
}
const status = (ctx, state) => {
  const pending = state === 'waiting'
  const attached = state === 'attached'
  Object.assign(ctx.a, {
    status: state === 'unloaded' ? 'notLoaded' : 'idle',
    planReleasePending: pending,
    attachNote: pending ? '正在等待 Codex 卸载会话，卸载后请手动恢复。' : '',
    attached,
    canSend: attached,
  })
  ctx.versions.east.revision++
  ctx.publish()
}
async function onscreen(c) {
  return c.evaluate((el) => {
    const { left, right, top, bottom, width, height } = el.getBoundingClientRect()
    return (
      left >= 0 &&
      right <= innerWidth &&
      top >= 0 &&
      bottom <= innerHeight &&
      document.elementFromPoint(left + width / 2, top + height / 2) === el
    )
  })
}
export async function release(workbench, prepare) {
  const medium = 'W19-789',
    short = 'W19-790',
    desktop = 'W19-791',
    esc = 'W19-792',
    tap = 'W19-793',
    notice = 'W19-449',
    cancelled = 'W19-451',
    posted = 'W19-452',
    done = 'W19-453',
    waiting = 'W19-459',
    restore = 'W19-461',
    resumed = 'W19-462',
    advice = 'W19-795'
  for (const [id, width, height] of [
    [medium, 375, 570],
    [short, 740, 320],
    [desktop, 1280, 625],
  ]) {
    await workbench(
      async (ctx) => {
        const { page: p, open, input, versions, a, commandWrites, lifecycleWrites } = ctx
        const posts = [],
          reads = []
        await p.route('**/targets/east/threads/shared/plan-release*', (r) => {
          const req = r.request(),
            url = new URL(req.url()),
            ref = { targetId: 'east', threadId: 'shared', epoch: versions.east.epoch }
          if (req.method() === 'GET') {
            reads.push(url.searchParams.get('epoch'))
            return r.fulfill({
              json: { ...ref, state: 'ready', enabled: true, revision: revision(reads.length) },
            })
          }
          const body = req.postDataJSON()
          posts.push([req.method(), url.pathname, body])
          return r.fulfill({
            json: {
              ...ref,
              operationId: body.operationId,
              state: 'confirmed',
              action: 'plan_release',
              reviewed: false,
              updatedAt: 2,
            },
          })
        })
        await open()
        await input.fill('不会随订阅变化消失')
        await button(p.locator('.chat-header'), prepared).tap()
        const plan = panel(p, prepared)
        await plan.locator('.plan-tool summary').tap()
        const review = panel(p, '确认应用计划工具')
        const apply = button(plan, '应用到原会话')
        const cancel = button(review, '取消')
        const yes = button(review, '确认应用')
        for (const [action, which] of [
          ['escape', esc],
          ['tap', tap],
          ['cancel', cancelled],
        ]) {
          await apply.tap()
          await exact(review, a.title).waitFor()
          const bounds = await review
            .locator('.dialog-body')
            .evaluate((e) => [getComputedStyle(e).overflowY, e.scrollHeight > e.clientHeight])
          check(
            id,
            [
              p.viewportSize(),
              await exact(review, a.title).isVisible(),
              await focused(cancel),
              await onscreen(cancel),
              await onscreen(yes),
              bounds[0],
              posts,
            ],
            [{ width, height }, true, true, true, true, 'auto', []],
          )
          if (width === 740) {
            check(id, bounds[1], true)
          }
          const message = await review.innerText()
          check(
            notice,
            [
              /开启.*本账号所有 RC\s*页面.*这一条会话.*保留原目标/s.test(message),
              /MCP 连接.*临时状态.*手动恢复/s.test(message),
              /其他终端.*其他 RC 账号.*75 秒.*恢复监控/s.test(message),
              posts,
            ],
            [true, true, true, []],
          )
          if (action === 'tap') await p.touchscreen.tap(3, 3)
          else if (action === 'escape') await p.keyboard.press('Escape')
          else await cancel.tap()
          await review.waitFor({ state: 'hidden' })
          check(
            which,
            [await plan.isVisible(), await focused(apply), await apply.isEnabled(), await yes.count(), posts],
            [true, true, true, 0, []],
          )
        }
        await apply.tap()
        await yes.evaluate((e) => {
          e.click()
          e.click()
        })
        const success = plan.getByText(/已暂停本会话的 RC 订阅.*恢复会话.*手动恢复/)
        await success.waitFor()
        const [method, path, { operationId, ...body }] = posts[0]
        check(
          posted,
          [
            reads,
            method,
            path,
            body,
            /^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/i.test(operationId),
            posts.length,
            commandWrites,
            lifecycleWrites,
          ],
          [
            Array(4).fill(versions.east.epoch),
            'POST',
            '/api/v2/targets/east/threads/shared/plan-release',
            { confirmed: true, connectionEpoch: versions.east.epoch, expectedRevision: revision(4) },
            true,
            1,
            [],
            [],
          ],
        )
        check(
          done,
          [await success.isVisible(), await apply.count(), await yes.count(), posts.length],
          [true, 0, 0, 1],
        )
        check(done, [await button(plan, '关闭计划工具').isDisabled(), await apply.count()], [true, 0])
        if (id === desktop) return
        status(ctx, 'waiting')
        await plan.getByText(/正在等待 Codex 卸载会话/).waitFor({ timeout: 16000 })
        check(
          waiting,
          [
            await apply.count(),
            await input.count(),
            await button(p, '恢复会话').count(),
            await button(p, '接入会话').count(),
            lifecycleWrites,
            commandWrites,
          ],
          [0, 0, 0, 0, [], []],
        )
        if (id === short) {
          status(ctx, 'unloaded')
          const recover = button(p, '恢复会话')
          await recover.waitFor({ timeout: 15000 })
          await plan.waitFor({ state: 'hidden' })
          check(
            restore,
            [
              await recover.isEnabled(),
              await plan.count(),
              await p.locator('.chat-heading h2').innerText(),
              posts.length,
              lifecycleWrites,
              commandWrites,
            ],
            [true, 0, '项目 A', 1, [], []],
          )
          return
        }
        status(ctx, 'attached')
        const transient = p.getByText(/会话未卸载，RC 已恢复监控/)
        const explanation = plan.getByText(/未能卸载.*恢复监控.*旧设置.*其他终端.*桌面客户端.*RC 账号/)
        await explanation.waitFor({ timeout: 15000 })
        check(
          resumed,
          [
            await transient.isVisible(),
            await explanation.isVisible(),
            await button(p, '恢复会话').count(),
            await input.inputValue(),
            posts.length,
            lifecycleWrites,
            commandWrites,
          ],
          [true, true, 0, '不会随订阅变化消失', 1, [], []],
        )
        await transient.waitFor({ state: 'hidden' })
        check(
          advice,
          [
            await explanation.isVisible(),
            await plan.isVisible(),
            await transient.count(),
            posts.length,
            lifecycleWrites,
            commandWrites,
          ],
          [true, true, 0, 1, [], []],
        )
      },
      { viewport: { width, height }, hasTouch: true },
      prepare,
    )
  }
}
