// Each setting is an explicit gesture on an attached, idle synthetic native
// session. No goal, message, command or task write is allowed.
import { api, narrow, button, check, pair, fixture } from './registry_fixture.mjs'
import { reader, signal, rust, exact, selectActive } from './plan_fixture.mjs'
import { setTimeout as wait } from 'node:timers/promises'
const operationIds = new Set()
let expected
function permit(q) {
  if (reader.permit(q)) return true
  if (legacy() || !expected || q.url() !== expected.path + '/settings' || q.method() !== 'PATCH') return false
  const { operationId, connectionEpoch, collaborationMode, expectedModeRevision, ...extra } = q.postDataJSON()
  if (
    !operationId ||
    operationIds.has(operationId) ||
    connectionEpoch !== expected.epoch ||
    collaborationMode !== expected.mode ||
    !expectedModeRevision ||
    Object.keys(extra).length
  )
    return false
  operationIds.add(operationId)
  expected = undefined
  return true
}
async function run(page, writes, activate) {
  const { plan, header, requests, read, path, base, control, epoch, settings, deviceId, target, raw } =
    await selectActive(page, activate)
  const box = page.getByRole('checkbox', { name: 'Plan 模式' })
  const label = page.locator('.composer-status label.plan-mode')
  const start = button(plan, '开启 Plan')
  const modeButton = plan.locator('button.plan-mode')
  const note = page.locator('.mode-note')
  const draft = page.getByLabel('会话消息输入', { exact: true })
  const text = 'reserved synthetic draft'
  const patch = path + '/settings'
  const capability = path + '/collaboration?' + new URLSearchParams({ epoch })
  const operations = base + '/operations?' + new URLSearchParams({ threadId: raw })
  const targets = api + 'targets'
  const live = async () => page.locator('.plan-mode input:enabled').waitFor({ timeout: 18000 })
  const command = (q) => q.url() === patch
  const scoped = (r) => r.ok() && r.request().headers()['x-rc-device'] === deviceId
  await draft.fill(text)
  await read('plan', () => activate(header))
  await start.waitFor()
  check(
    'W19-315',
    !settings.thread.modeRevision &&
      !settings.thread.collaborationMode &&
      (await label.innerText()) === 'Plan 待核对' &&
      (await box.isDisabled()) &&
      (await box.evaluate((el) => el.indeterminate)) &&
      (await start.isDisabled()),
    '无模式或修订时复选框半选，显示 Plan 待核对，输入区及计划浮窗均禁用切换',
  )
  if (!narrow) await label.hover()
  const unavailable = await label.getAttribute('title')
  if (legacy()) {
    await signal('default')
    await activate(button(plan, '关闭工作计划'))
    if (narrow) await activate(button(page, '返回会话列表'))
    const row = (name) =>
      page
        .locator('.thread-entry')
        .filter({ has: exact(page, name) })
        .locator('.thread-row')
    await activate(row('alpha history'))
    await button(page, '恢复会话').waitFor()
    if (narrow) await activate(button(page, '返回会话列表'))
    const [fresh] = await Promise.all([page.waitForResponse(control), activate(row('alpha current'))])
    const { thread } = await fresh.json()
    await read('plan', () => activate(header))
    await start.waitFor()
    await box.evaluate((el) => el.click())
    await start.evaluate((el) => el.click())
    check(
      'W19-313.unavailable',
      scoped(fresh) &&
        thread.id === raw &&
        !thread.modeRevision &&
        !thread.collaborationMode &&
        (await box.isVisible()) &&
        (await box.isDisabled()) &&
        (await box.evaluate((el) => el.indeterminate)) &&
        (await start.isDisabled()) &&
        !requests.some((q) => q.url() === capability || command(q)),
      'Rust 在合成原生模式事件及重新选择后仍无模式和修订，开关半选且两处均禁用，无能力查询或设置写入',
    )
    return
  }
  await signal('default')
  await live()
  if (!narrow) {
    await label.hover()
    check(
      'W19-316',
      unavailable === '无法核实原生设置，请在原终端核对模式。' &&
        (await label.getAttribute('title')) === '切换会影响同一会话的其他客户端，保留当前草稿。',
      '悬停标签，修订未核实时提示终端核对，已核实时提示跨端影响与草稿保留',
    )
  }
  check(
    'W19-317',
    (await box.isEnabled()) &&
      !(await box.isChecked()) &&
      !(await box.evaluate((el) => el.indeterminate)) &&
      (await start.isEnabled()) &&
      (await draft.inputValue()) === text,
    '已接入空闲可写会话核对到默认模式和修订后两处同时可用，保留原草稿',
  )
  if (narrow) {
    await activate(button(plan, '缩小工作计划'))
    await button(plan, '放大工作计划').waitFor()
    await plan.focus()
    for (let k = 0; k < 3; k++) await page.keyboard.press('ArrowUp')
  }
  let blocked
  await page.route(capability, async (route) => {
    if (route.request().method() !== 'GET' || !blocked) return route.fallback()
    const hold = blocked
    const response = await route.fetch({ maxRedirects: 0 })
    hold.arrived.resolve()
    await hold.resume.promise
    await route.fulfill({ response })
  })
  const rows = [
    ['input', narrow ? 'W19-320' : 'W19-318', narrow ? 'W19-324' : 'W19-322'],
    ['label', narrow ? 'W19-677' : 'W19-319', narrow ? 'W19-678' : 'W19-323'],
    ['panel', narrow ? 'W19-524' : 'W19-522', narrow ? 'W19-529' : 'W19-527'],
    ...(narrow
      ? []
      : [
          ['input', 'W19-321', 'W19-325', 'Space'],
          ['panel', 'W19-526', 'W19-531', 'Space'],
          ['panel', 'W19-779', 'W19-780', 'Enter'],
        ]),
  ]
  let prior
  let completed = 0
  for (const [kind, on, off, key] of rows) {
    for (const value of [true, false]) {
      const id = value ? on : off
      const mode = value ? 'plan' : 'default'
      const original = value ? 'default' : 'plan'
      const n = requests.length
      const priorCount = operationIds.size
      const gesture = key || (narrow ? '轻点' : '点击')
      const entry = { label: '输入区标签', input: '输入区复选框', panel: '浮窗按钮' }[kind]
      const trigger = kind === 'label' ? label : kind === 'input' ? box : modeButton
      expected = { path, epoch, mode }
      blocked = { arrived: Promise.withResolvers(), resume: Promise.withResolvers() }
      const response = page.waitForResponse((r) => r.url() === patch)
      response.catch(() => undefined)
      const changed = page.waitForResponse(async (r) => {
        if (r.url() !== control || !scoped(r)) return false
        try {
          return (await r.json()).thread.collaborationMode === mode
        } catch {
          return false
        }
      })
      changed.catch(() => undefined)
      if (key) {
        await trigger.focus()
        await page.keyboard.press(key)
      } else if (kind === 'label') {
        const rect = await label.boundingBox()
        const options = { position: { x: rect.width - 14, y: rect.height / 2 } }
        if (narrow) await label.tap(options)
        else await label.click(options)
      } else await activate(trigger)
      let locked = false
      try {
        const reached = await Promise.race([
          blocked.arrived.promise.then(() => true),
          wait(5500, false, { ref: false }),
        ])
        if (reached) {
          locked =
            (await box.isDisabled()) &&
            (await modeButton.isDisabled()) &&
            (await plan.locator('.plan-request').isDisabled()) &&
            (await modeButton.innerText()) === '切换中…' &&
            (await label.innerText()) === '切换中…' &&
            (await box.isChecked()) !== value &&
            !(await note.count())
          await box.evaluate((el) => el.click())
          await modeButton.evaluate((el) => el.click())
        }
      } finally {
        blocked.resume.resolve()
        blocked = undefined
      }
      const [res, post] = await Promise.all([response, changed])
      const receipt = await res.json()
      const readBack = await post.json()
      await live()
      const seen = requests.slice(n)
      const save = seen.findIndex(command)
      const before = seen.slice(0, save)
      const after = seen.slice(save + 1)
      const collaboration = before.find((q) => q.url() === capability)
      // A periodic environment poll can interleave while H085 is held.
      // The reads supporting this change must all precede H085.
      const preflight = before.slice(0, before.indexOf(collaboration))
      const pre = preflight.findLast((q) => q.url() === control)
      const env = preflight.findLast((q) => q.url() === targets)
      const recent = preflight.findLast((q) => q.url() === operations)
      const get = async (q) => {
        const r = await q.response()
        if (!scoped(r)) throw Error()
        return r.json()
      }
      const caps = await get(collaboration)
      const snapshot = await get(pre)
      const t = snapshot.thread
      const targetState = (await get(env)).items.find((i) => i.id === target)
      const body = res.request().postDataJSON()
      const ready =
        pre &&
        recent &&
        env &&
        targetState.manageable &&
        targetState.connectionState === 'online' &&
        !!targetState.configRevision &&
        snapshot.targetId === target &&
        snapshot.epoch === epoch &&
        t.id === raw &&
        t.status === 'idle' &&
        t.attached &&
        !t.activeTurnId &&
        !t.pendingCount &&
        !t.pendingUncertain &&
        !t.flags.length &&
        t.collaborationMode === original &&
        !!t.modeRevision &&
        (!prior || t.modeRevision === prior) &&
        before.indexOf(pre) < before.indexOf(collaboration) &&
        before.indexOf(env) < before.indexOf(collaboration) &&
        before.indexOf(recent) < before.indexOf(collaboration) &&
        !(await get(recent)).items.some((i) => i.state !== 'confirmed')
      const allowed =
        caps.supported &&
        caps.mode === original &&
        caps.revision === t.modeRevision &&
        caps.targetId === target &&
        caps.threadId === raw &&
        caps.epoch === epoch &&
        body.expectedModeRevision === caps.revision
      const accepted =
        scoped(res) &&
        receipt.targetId === target &&
        receipt.threadId === raw &&
        receipt.operationId === body.operationId &&
        receipt.state === 'confirmed' &&
        receipt.action === 'settings' &&
        !expected &&
        operationIds.size === priorCount + 1 &&
        seen.filter(command).length === 1 &&
        body.collaborationMode === mode
      const settled =
        readBack.epoch === epoch &&
        readBack.thread.id === raw &&
        readBack.thread.modeRevision &&
        readBack.thread.modeRevision !== t.modeRevision &&
        readBack.thread.collaborationMode === mode &&
        (await box.isChecked()) === value &&
        (await modeButton.innerText()) === (value ? '关闭 Plan' : '开启 Plan') &&
        (await modeButton.isEnabled()) &&
        (await draft.inputValue()) === text
      check(
        id,
        locked && ready && allowed && accepted && settled,
        gesture + entry + '，以原修订仅提交一次 ' + mode + '，两处同步锁定，回执和读回均确认新模式，保留草稿',
      )
      if (!completed) {
        check('W19-331', ready, '提交前同设备读取目标、当前控制和近期操作，核实空闲、代次、修订一致且未受阻')
        check('W19-332', allowed, '提交前核对协作能力，两种模式受支持且模式及修订与控制快照一致')
        check(
          'W19-333',
          accepted,
          '只改变协作模式，回执匹配新操作号；原生层验证模型与推理值不变，没有额外设置',
        )
        check('W19-326', locked, '预检在途时，两处同步显示切换中并锁定，进度按钮同步禁用，重复触发未写入')
        check(
          'W19-313',
          settled && (await label.evaluate((el) => el.classList.contains('active'))),
          '输入区开关和浮窗均反映已确认的 Plan 选择，启用时标签高亮',
        )
        check(
          'W19-336',
          after.some((q) => q.url() === control) &&
            after.some((q) => q.url() === operations) &&
            after.some((q) => q.url() === targets) &&
            !after.some((q) => q.url().startsWith(base + '/threads?') || q.url().includes('/transcript?')),
          '写后按同一选择复核控制、操作与设备，未重读目录或正文',
        )
        await note.waitFor()
        check(
          'FE8.notice',
          (await note.innerText()).includes(
            '这条会话的其他客户端也会切到 Plan。直接发消息讨论，确认方案后再开始开发。',
          ),
          '首次确认进入模式后显示跨端影响及先讨论再开始的引导',
        )
        await activate(button(note, '关闭模式提示'))
        await note.waitFor({ state: 'detached' })
        check(
          'W19-328',
          (await box.isChecked()) && (await button(plan, '关闭 Plan').isEnabled()) && operationIds.size === 1,
          '明确关闭提示只清理说明，不撤销已确认设置',
        )
      } else if (completed === 2) {
        check(
          'W19-327',
          !(await note.count()) && value && settled,
          '同一工作台第二次进入 Plan 已确认，首次提醒不再重复',
        )
      } else if (kind === 'panel' && value && !key) {
        check(
          'W19-532',
          locked && accepted && settled,
          '从浮窗切换时共享锁定，阻止双击和更新请求，仅有一次已确认写入',
        )
      }
      prior = readBack.thread.modeRevision
      completed++
    }
  }
  check(
    'FE8.mode.bounds',
    completed === rows.length * 2 && writes.filter((u) => u === patch).length === completed,
    '所有操作各自写入一次，没有消息、目标或其他原生写入',
  )
}
await pair(() => fixture(narrow, run, permit))

function legacy() {
  return rust && process.argv[1] !== import.meta.dirname + '/fe11_goal_pair.mjs'
}
