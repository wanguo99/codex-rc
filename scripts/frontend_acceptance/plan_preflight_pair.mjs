// The peer updates its own fixture while the device GET is in flight.
// Only the original server response is passed back to the application.
import { api, narrow, button, check, pair, fixture } from './registry_fixture.mjs'
import { reader, signal, rust, exact, selectActive } from './plan_fixture.mjs'
import { setTimeout as wait } from 'node:timers/promises'
async function run(page, writes, activate) {
  const { plan, header, path, raw, base, epoch, target, deviceId, requests, control, read } =
    await selectActive(page, activate)
  const request = plan.locator('button.plan-request')
  const box = page.getByRole('checkbox', { name: 'Plan 模式' })
  const draft = page.getByLabel('会话消息输入', { exact: true })
  const text = 'unsent synthetic draft'
  const send = page.locator('button.send')
  await draft.fill(text)
  await read('plan', () => activate(header))
  await request.waitFor()
  if (narrow) {
    await activate(button(plan, '缩小工作计划'))
    await plan.focus()
    for (let j = 0; j < 3; j++) await page.keyboard.press('ArrowUp')
  }
  await signal('default')
  if (rust) {
    for (const step of ['typed', 'reset', 'discussion', 'ordinary', 'peer', 'question']) await signal(step)
    const d = await read('plan', () => activate(button(plan, '刷新')))
    check(
      'FE8.plan.pending',
      !d.thread.modeRevision &&
        d.thread.status === 'active' &&
        d.thread.pendingCount === 1 &&
        (await box.isDisabled()) &&
        (await request.isDisabled()) &&
        !requests.some((q) => q.url() === path + '/messages'),
      'Rust 只读分区反映新的轮次和待答问题，模式修订缺失时保持禁用，不推断已执行消息预检',
    )
    return
  }
  let race
  await page.route(control, async (route) => {
    if (route.request().method() !== 'GET' || !race) return route.fallback()
    const state = race
    race = undefined
    await signal(state.step)
    await wait(180)
    const response = await route.fetch({ maxRedirects: 0 })
    state.seen.resolve(await response.json())
    await route.fulfill({ response })
  })
  for (const step of ['typed', 'discussion', 'ordinary', 'peer', 'question']) {
    const ordinary = step === 'typed'
    if (step === 'discussion') {
      await signal('reset')
      await button(plan, '开启 Plan').waitFor()
    }
    await plan.locator('button.plan-request:enabled').waitFor({ timeout: 18000 })
    if (step === 'peer') await button(plan, '开启 Plan').waitFor()
    const title = await request.getAttribute('title')
    const origin = await box.isChecked()
    const old = await (await requests.findLast((q) => q.url() === control).response()).json()
    const n = requests.length
    const state = (race = { step, seen: Promise.withResolvers() })
    await activate(ordinary ? send : request)
    const data = await Promise.race([state.seen.promise, wait(6000, null, { ref: false })])
    const t = data?.thread
    const message =
      step === 'peer'
        ? '该会话已有新输入或新一轮，请核对后再发送。'
        : step === 'question'
          ? '会话状态已变化，请核对后再更新计划。'
          : 'Plan 模式已变化，请核对后再发送。'
    const error = ordinary ? exact(page, message).first() : exact(plan, message)
    await error.waitFor()
    if (step !== 'peer' && step !== 'question')
      await button(plan, origin ? '开启 Plan' : '关闭 Plan').waitFor()
    if (step === 'peer') await plan.locator('button.plan-request[title="追加消息核对进度"]:enabled').waitFor()
    const qs = requests.slice(n)
    const consulted = (url) =>
      qs.some((q) => q.url() === url && q.method() === 'GET' && q.headers()['x-rc-device'] === deviceId)
    const checked =
      old.thread.id === raw &&
      t.id === raw &&
      data.targetId === target &&
      data.epoch === epoch &&
      consulted(control) &&
      consulted(api + 'targets') &&
      consulted(base + '/operations?' + new URLSearchParams({ threadId: raw })) &&
      (await error.isVisible()) &&
      (await draft.inputValue()) === text &&
      !requests.some((q) => q.url() === path + '/messages' || q.url() === path + '/settings')
    if (step === 'peer') {
      check(
        'W19-352',
        checked &&
          title === '发消息整理阶段清单' &&
          !old.thread.activeTurnId &&
          t.activeTurnId === 'synthetic-peer-turn' &&
          old.inputVersion &&
          old.inputVersion !== data.inputVersion &&
          t.collaborationMode === 'default',
        '准备空闲进度请求时对端进入新轮并录入消息，复验到输入修订与轮次变化，显示核对提示，不改派为追加',
      )
    } else if (step === 'question') {
      check(
        'W19-354',
        checked &&
          title === '追加消息核对进度' &&
          old.thread.activeTurnId === t.activeTurnId &&
          !old.thread.pendingCount &&
          t.pendingCount === 1 &&
          (await request.isDisabled()),
        '追加预检出现同轮结构化问题，提示会话状态变化，不请求更新或自动回答',
      )
    } else {
      const changed =
        checked &&
        origin === (step === 'ordinary') &&
        t.collaborationMode === (origin ? 'default' : 'plan') &&
        (await box.isChecked()) !== origin
      if (ordinary) {
        check('W19-344', changed, '普通发送预检时对端进入 Plan，原草稿完整保留并提示先核对，未发 H096')
      } else {
        const unchanged = changed && title === (origin ? '发消息整理方案' : '发消息整理阶段清单')
        if (!origin)
          check('W19-353', unchanged, '进度请求预检时对端进入 Plan，显示模式变化，不转为方案生成或继续启动')
        check(
          origin ? 'W19-776.toSteps' : 'W19-776.toProposal',
          unchanged,
          origin
            ? '原本的讨论请求在新普通模式下不能被当作进度指令'
            : '原本的进度请求在新讨论模式下不能自动变为方案请求',
        )
      }
    }
  }
}
await pair(() => fixture(narrow, run, reader.permit))
