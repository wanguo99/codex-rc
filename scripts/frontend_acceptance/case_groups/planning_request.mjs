import { check } from './check.mjs'

const request = (p) => p.locator('button.plan-request')
const hidden = (p) => p.locator('[data-swipe=task]').count()
const text = (p, value) => p.getByText(value, { exact: true })
export async function sending(p) {
  const id = 'W19-355'
  await request(p).evaluate((el) => el.click())
  check(
    id,
    [
      await request(p).isDisabled(),
      await text(p, '正在发送计划请求').isVisible(),
      await p.evaluate(() => window.callsToProgress.length),
    ],
    [true, true, 1],
  )
}
export async function failed(p, action) {
  const retry = 'W19-357',
    retained = 'W19-358'
  check(
    retry,
    [
      await action.isEnabled(),
      await text(p, '合成核对失败').isVisible(),
      await p.evaluate(() => window.callsToProgress.length),
    ],
    [true, true, 1],
  )
  for (const mode of ['plan', 'default']) {
    await p.evaluate((mode) => {
      window.props.thread.collaborationMode = mode
    }, mode)
    check(
      retained,
      [
        await action.isEnabled(),
        await text(p, '合成核对失败').isVisible(),
        await p.evaluate(() => window.callsToProgress.length),
      ],
      [true, true, 1],
    )
  }
}
export async function waiting(p, action) {
  const id = 'W19-356'
  check(
    id,
    [
      await text(p, '已发送，等待 Codex 回复').isVisible(),
      await action.isDisabled(),
      await p.getByRole('progressbar').count(),
      await text(p, '合成核对失败').count(),
      await p.evaluate(() => window.callsToProgress.length),
    ],
    [true, true, 0, 0, 2],
  )
}
export async function released(p, action) {
  const id = 'W19-358'
  check(
    id,
    [
      await action.isEnabled(),
      await text(p, '已发送，等待 Codex 回复').count(),
      await p.evaluate(() => window.callsToProgress.length),
    ],
    [true, 0, 2],
  )
}
export async function abort(p) {
  const id = 'W19-359'
  check(
    id,
    await p.evaluate(() => [
      window.cancelled,
      window.callsToProgress.length,
      document.querySelectorAll('.plan-request').length,
    ]),
    [true, 3, 0],
  )
}
export async function invalid(p, panel, adjust) {
  const id = 'W19-347'
  check(
    id,
    [await request(panel).isDisabled(), await text(panel, '请核对会话模式、待办和权限').isVisible()],
    [true, true],
  )
  await adjust(p, { activeTurnId: 'running', status: 'active' })
  check(
    id,
    [
      await request(panel).isDisabled(),
      await text(panel, '本轮结束后可请求计划').isVisible(),
      await text(panel, '请核对会话模式、待办和权限').count(),
    ],
    [true, true, 0],
  )
}
export async function loading(panel) {
  const id = 'W19-796'
  check(
    id,
    [
      await panel.getByText('正在处理…', { exact: true }).count(),
      await request(panel).isDisabled(),
      await panel.getByText(/本轮结束后可请求计划|请核对会话模式、待办和权限/).count(),
    ],
    [1, true, 0],
  )
}
export async function lock(p, panel, swipe) {
  const id = 'W19-671',
    other = 'W19-355'
  await p.setViewportSize({ width: 390, height: 820 })
  await swipe(panel.locator('.dialog-body'), 60, 176, 0, 'hold')
  check(
    id,
    [
      await hidden(p),
      await p.evaluate(() => window.sample.backs),
      await text(panel, '正在发送计划请求').isVisible(),
    ],
    [0, 0, true],
  )
  check(
    other,
    [
      await request(panel).isDisabled(),
      await panel.locator('.plan-mode').isDisabled(),
      await panel.locator('.plan-goal').isDisabled(),
    ],
    [true, true, true],
  )
}
export async function unlock(p, panel, swipe) {
  const id = 'W19-671'
  await swipe(panel.locator('.dialog-body'), 60, 176, 0, 'hold')
  check(
    id,
    [
      await hidden(p),
      await text(panel, '已发送，等待 Codex 回复').isVisible(),
      await request(panel).isDisabled(),
    ],
    [1, true, true],
  )
  await panel.locator('.dialog-body').dispatchEvent('touchcancel')
}
export async function tools(p, panel, phase) {
  const id = { reading: 'W19-672', pending: 'W19-675', release: 'W19-676', active: 'W19-676' }[phase]
  const el = panel.locator('.plan-tool')
  const tags = { reading: /正在核对配置/, pending: /保存结果待核对/ }
  check(
    id,
    [
      await hidden(p),
      await p.evaluate(() => window.sample.backs),
      await el.evaluate((el) => el.open),
      phase === 'active'
        ? await panel.locator('.plan-mode').isEnabled()
        : phase === 'release'
          ? await p.getByRole('button', { name: '确认应用', exact: true }).count()
          : await panel.getByText(tags[phase]).count(),
    ],
    [Number(phase === 'active'), 0, phase !== 'pending', phase === 'active' ? true : 1],
  )
}
