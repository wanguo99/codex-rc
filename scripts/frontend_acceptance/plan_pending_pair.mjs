// Negative proof only. These checks do not claim the idle shortcut opened.
import { narrow, button, check, pair, fixture } from './registry_fixture.mjs'
import { reader, exact, signal, rust, selectActive } from './plan_fixture.mjs'
import { setTimeout as wait } from 'node:timers/promises'
async function run(page, writes, activate) {
  const { header, plan, path, read, transcript } = await selectActive(page, activate)
  const status = page.locator('.composer-status')
  const active = status.locator('.working')
  const shortcut = status.locator('.view-plan')
  const safe = () => !writes.some((u) => u.startsWith(path + '/') && !u.startsWith(path + '/reading?'))
  const pending = exact(plan, 'Codex 正在整理新方案…')
  const refresh = button(plan, '刷新')
  await signal('fragment')
  await exact(transcript, 'alpha paired message fragment').waitFor()
  const start = await read('plan', () => activate(header))
  if (!rust) await pending.waitFor()
  else await exact(plan, '还没有方案').waitFor()
  check(
    'FE8.pending.before',
    start.thread.attached &&
      !!start.thread.activeTurnId &&
      !!start.proposalPending === !rust &&
      !start.proposal &&
      (await active.isVisible()) &&
      !(await shortcut.count()) &&
      safe(),
    rust
      ? '活动轮真实 H088 没有整理标记，不推断可用快捷入口'
      : '原生活动轮有方案增量，H088 显示整理中，输入区只显示工作状态',
  )
  await signal('status')
  await exact(transcript, 'alpha paired message fragment status').waitFor()
  const interim = await read('plan', () => activate(refresh))
  if (rust) await active.waitFor({ state: 'detached', timeout: 18000 })
  check(
    'FE8.pending.interim',
    interim.thread.status === 'idle' &&
      !!interim.thread.activeTurnId === !rust &&
      !!interim.proposalPending === !rust &&
      !!interim.thread.proposalPending === !rust &&
      !(await shortcut.count()) &&
      (await active.isVisible()) === !rust &&
      safe(),
    rust
      ? '线程状态更新为空闲，H088 不提供方案整理标记和入口'
      : '先收到线程空闲通知时，H088 仍持有同一活动轮及整理标记。输入区保留工作状态，不提供整理快捷入口',
  )
  await signal('ended')
  await active.waitFor({ state: 'detached', timeout: 20000 })
  await wait(200)
  const final = await read('plan', () => activate(refresh))
  await exact(plan, '还没有方案').waitFor()
  check(
    'FE8.pending.ended',
    !final.thread.activeTurnId &&
      final.thread.status === 'idle' &&
      !final.thread.proposalPending &&
      !final.proposalPending &&
      !final.proposal &&
      !(await pending.count()) &&
      !(await shortcut.count()) &&
      safe(),
    '原生轮次结束后没有完整方案，H088 不再报告整理状态，不将片段提升为入口。未模拟空闲且仍整理的正向投影',
  )
}
await pair(() => fixture(narrow, run, reader.permit))
