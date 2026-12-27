import { check } from './check.mjs'

export function loaded(values) {
  check('W08-016', values[0], true)
  check('W08-017', values[1], false)
  check('W08-018', values[2], null)
}

export function failure(labels) {
  check('W08-022', labels[0], '设备读取繁忙，正在重试')
  check('W08-023', labels[1], '请求频率过高，稍后重试')
  check('W08-024', labels[2], '设备连接已变化')
  check('W08-025', labels[3], '设备暂时无响应')
  check('W08-026', labels[4], '读取超时，正在重试')
  check('W08-027', labels[5], '读取失败，正在重试')
}

export async function expired(page, endpoint, commands, lifecycle, writes) {
  const id = {
    targets: 'W08-111',
    'targets/east/active-threads': 'W08-112',
    'targets/east/threads': 'W08-113',
  }[endpoint]
  check(
    id,
    [
      await page.getByRole('heading', { name: '登录工作台' }).isVisible(),
      await page.locator('.workspace,.thread-row').count(),
      commands.length,
      lifecycle.length,
      writes.length,
    ],
    [true, 0, 0, 0, 0],
  )
}

export async function connection(page, patch, state, live, cold) {
  const [id, label, online] = cold
    ? ['W08-091', '历史', 0]
    : live
      ? ['W08-092', '实时', 1]
      : ['W08-093', '重连中', 0]
  check(id, [(await state.textContent()).trim(), await state.locator('.online').count()], [label, online])
  if (live && cold) await status(page, patch)
}

export async function status(page, patch) {
  const scenarios = [
    ['W08-083', { status: 'idle', needsAttention: true }, '等待交互'],
    ['W08-084', { status: 'idle', needsAttention: true, blockingAttention: false }, '异步提问'],
    ['W08-085', { status: 'active', needsAttention: true }, '正在执行'],
    ['W08-086', { status: 'idle', planReleasePending: true }, '等待卸载'],
    ['W08-087', { status: 'idle' }, '空闲'],
    ['W08-088', { status: 'notLoaded' }, '未加载'],
    ['W08-089', { status: 'systemError' }, '异常'],
    ['W08-090', { status: 'unknown' }, '正在核对任务状态'],
  ]
  const dot = page.locator('.session-header-status')
  for (const [id, thread, expected] of scenarios) {
    const view = await page.evaluate(async (thread) => {
      const { statusText } = await import('/src/workspace/sessionPresentation.ts')
      const { sessionStatusTone } = await import('/src/domain/sessionStatus.ts')
      const muted = thread.status === 'active'
      const loaded = thread.status !== 'notLoaded'
      return {
        status: statusText(thread, muted),
        statusTone: sessionStatusTone(thread, loaded, muted),
        quick: !!thread.needsAttention && !muted,
      }
    }, thread)
    await patch(page, { ...view, live: true, cold: false })
    const label = page.locator('.chat-sub')
    const accessible = label.locator('.running-label')
    const running = thread.status === 'active'
    const text = running ? await accessible.getAttribute('aria-label') : (await label.innerText()).trim()
    check(
      id,
      [text, await accessible.count(), await label.getByRole('button').count()],
      [expected, Number(running), Number(!!thread.needsAttention && !running)],
    )
    const signal = {
      'W08-083': ['W08-079', 'waiting', '待交互'],
      'W08-085': ['W08-080', 'running', '工作中'],
      'W08-087': ['W08-081', 'idle', '活跃且空闲'],
      'W08-090': ['W08-082', 'cold', '非活跃或状态未知'],
    }[id]
    if (signal) {
      const [lamp, tone, caption] = signal
      check(
        lamp,
        [
          await dot.evaluate((el, name) => el.classList.contains(name), tone),
          await dot.getAttribute('title'),
          await dot.getAttribute('aria-hidden'),
        ],
        [true, caption, 'true'],
      )
    }
  }
}
