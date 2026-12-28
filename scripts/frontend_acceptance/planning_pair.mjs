// Real paired HTTP, WSS and synthetic SSH. No response payloads are manufactured.
import { createConnection } from 'node:net'
import { once } from 'node:events'
import assert from 'node:assert/strict'
import {
  api,
  mode,
  narrow,
  password,
  origin,
  button,
  field,
  login,
  fixture,
  pair,
  check,
} from './registry_fixture.mjs'

const python = mode === 'python'
const objective = '合成暂停目标'
let path, base, id, epoch, target, expectation, versions
const socketPath = process.env.RC_PLAN_FIXTURE_SOCKET
delete process.env.RC_PLAN_FIXTURE_SOCKET
const requests = []
const operations = []
const exact = (root, name) => root.getByText(name, { exact: true })
const dialog = (page, name) => page.getByRole('dialog', { name, exact: true })
async function signal(step) {
  const socket = createConnection(socketPath)
  try {
    const done = once(socket, 'data', { signal: AbortSignal.timeout(8000) })
    socket.write(step + '\n')
    assert.equal((await done)[0].toString(), 'ok')
  } finally {
    socket.destroy()
  }
}

function permit(req) {
  if (!path || req.method() !== 'PATCH') return false
  const body = req.postDataJSON()
  if (req.url() === base + '/preferences') {
    const { connectionEpoch, scope, revision, data } = body
    return (
      !!connectionEpoch &&
      !!scope &&
      Number.isSafeInteger(revision) &&
      Object.keys(data).sort().join() === 'manualOrder,pins,seen' &&
      !data.pins.length &&
      !data.manualOrder.length &&
      Object.keys(data.seen).length === 1 &&
      !!data.seen[id]
    )
  }
  if (req.url().startsWith(path + '/reading?')) {
    const query = new URL(req.url()).searchParams
    return !!query.get('epoch') && !!query.get('scope') && query.get('archived') === 'false'
  }
  if (!python || !expectation || req.url() !== expectation.url) return false
  const { operationId, connectionEpoch, ...fields } = body
  if (!operationId || operations.includes(operationId) || connectionEpoch !== epoch) return false
  try {
    assert.deepEqual(fields, expectation.fields)
  } catch {
    return false
  }
  operations.push(operationId)
  expectation = undefined
  return true
}

async function change(page, activate, trigger, action, fields, code) {
  const url = path + (action === 'goal' ? '/goal' : '/settings')
  expectation = { url, fields }
  const [res] = await Promise.all([
    page.waitForResponse((r) => r.url() === url && r.request().method() === 'PATCH'),
    activate(trigger),
  ])
  const receipt = await res.json()
  check(
    code,
    res.ok() &&
      !expectation &&
      receipt.targetId === target &&
      receipt.threadId === id &&
      receipt.operationId === operations.at(-1) &&
      receipt.state === 'confirmed' &&
      receipt.action === action,
    '只允许指定字段、同一代次和全新操作号，真实回执确认同一目标、会话、操作和动作',
  )
}

async function details(page, activate, trigger, section = 'plan', name = section) {
  const [res] = await Promise.all([
    page.waitForResponse(path + '/details?section=' + section),
    activate(trigger),
  ])
  const data = await res.json()
  check(
    'FE8.H088.' + name,
    res.ok() &&
      !res.headers()['x-rc-stub'] &&
      res.request().method() === 'GET' &&
      data.targetId === target &&
      data.epoch === epoch &&
      data.threadId === id &&
      data.thread.id === id,
    '按分区只读取当前目标、代次及会话，内外会话号一致',
  )
  if (!python) {
    const missing = ['children', 'goal', 'plan', 'lastPlan', 'proposal', 'adoptedProposal']
    check(
      'FE8.Rust.H088.' + name,
      missing.every((key) => data[key] === null) &&
        !('planConfirmedAt' in data) &&
        !('lastPlanConfirmedAt' in data) &&
        !('proposalPending' in data),
      'H088 成功返回会话范围，children、goal、plan、lastPlan、proposal、adoptedProposal 为 null，未返回阶段时间和 proposalPending',
    )
  }
  return data
}

async function plans(page, activate) {
  const toggle = button(page.locator('.chat-header'), '工作计划')
  const panel = dialog(page, '工作计划')
  const none = exact(panel, '还没有方案')
  const first = await details(page, activate, toggle)
  await none.waitFor()
  check(
    narrow ? 'W19-003' : 'W19-002',
    first.plan === null &&
      first.proposal === null &&
      (await toggle.getAttribute('aria-expanded')) === 'true' &&
      !(await panel.locator('.plan-steps,progress').count()) &&
      (await button(panel, '复制计划示例').isVisible()),
    '标题打开空 H088，说明无方案且不虚构阶段或进度',
  )

  const input = field(page, '会话消息输入')
  const draft = '合成计划草稿'
  await input.fill(draft)
  await activate(toggle)
  await panel.waitFor({ state: 'detached' })
  check(
    narrow ? 'W19-006' : 'W19-005',
    (await toggle.getAttribute('aria-expanded')) === 'false' &&
      (await toggle.evaluate((el) => el === document.activeElement)) &&
      (await input.inputValue()) === draft,
    '再次按标题按钮关闭计划，按钮收起并取回焦点，原输入仍在',
  )
  await input.fill('')
  const reopen = narrow ? activate : (el) => el.press('Enter')
  const reopened = await details(page, reopen, toggle, 'plan', 'reopen')
  await none.waitFor()
  if (!narrow)
    check(
      'W19-004',
      reopened.plan === null &&
        (await toggle.getAttribute('aria-expanded')) === 'true' &&
        (await panel.isVisible()),
      '桌面从标题按钮按 Enter 打开并单独读取 H088 计划',
    )
  // Hold a fully received, genuine HTTP reply before its caller sees it. The
  // browser still receives the AbortSignal, including a real network abort if
  // the reply has not arrived yet. Releasing late must not replace a new plan.
  await page.evaluate((url) => {
    const real = window.fetch
    const late = (window.latePlan = {})
    const gate = new Promise((done) => (late.release = done))
    window.fetch = async (...args) => {
      if (new URL(args[0], location.href).href !== url) return real(...args)
      window.fetch = real
      const result = await real(...args)
      late.signal = args[1].signal
      const json = result.json.bind(result)
      result.json = async () => {
        const data = await json()
        late.empty = result.ok && data.plan === null
        await gate
        late.returned = true
        return data
      }
      return result
    }
  }, path + '/details?section=plan')
  await activate(button(panel, '刷新'))
  await page.waitForFunction(() => window.latePlan.empty)
  check(
    'W19-050',
    (await button(panel, '刷新').isDisabled()) && (await exact(panel, '正在处理…').isVisible()),
    '等待原始空响应时显示忙态并禁止重复刷新',
  )
  await activate(page.locator('.chat-heading h2'))
  await panel.waitFor({ state: 'detached' })
  check(
    'W19-052',
    (await page.evaluate(() => window.latePlan.signal.aborted && !window.latePlan.returned)) &&
      (await toggle.getAttribute('aria-expanded')) === 'false',
    '读取中点击窗外卸载计划并中止详情信号',
  )
  await signal('steps')
  await exact(page.locator('.transcript'), 'alpha paired message stage').waitFor()
  const next = await details(page, activate, toggle, 'plan', 'afterSteps')
  if (python) await exact(panel, '当前阶段 2').waitFor()
  else await none.waitFor()
  await page.evaluate(async () => {
    window.latePlan.release()
    await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))
  })
  check(
    narrow ? 'W19-755' : 'W19-754',
    (await page.evaluate(() => window.latePlan.returned)) &&
      (await toggle.getAttribute('aria-expanded')) === 'true' &&
      (await panel.isVisible()) &&
      (python ? !(await none.count()) : await none.isVisible()),
    '同会话重开后放行旧响应，窗口仍展开并保持本次读取状态',
  )
  if (python) {
    const steps = panel.getByRole('list', { name: '本轮阶段' })
    const active = steps.locator('[aria-current="step"]')
    const meter = panel.getByRole('progressbar', { name: '已完成阶段' })
    check(
      'W19-108',
      next.plan?.turnId === 'synthetic-turn' &&
        next.planConfirmedAt > 0 &&
        next.plan.steps.length === 2 &&
        next.plan.steps[0].step === '核对输入' &&
        next.plan.steps[0].status === 'completed' &&
        next.plan.steps[1].step === '核对结果' &&
        next.plan.steps[1].status === 'inProgress' &&
        (await steps.locator('li').count()) === 2,
      '同通道阶段事件在正文增量前抵达，H088 返回原轮次两项阶段',
    )
    check(
      'W19-109',
      (await active.count()) === 1 &&
        (await active.getAttribute('value')) === '2' &&
        (await exact(active, '核对结果').isVisible()) &&
        (await exact(active, '进行中').isVisible()) &&
        (await exact(panel, '当前阶段 2').isVisible()),
      '唯一进行中项的原始编号和内容与摘要一致',
    )
    check(
      'W19-110',
      (await exact(panel, '已完成 1 / 2').isVisible()) &&
        (await exact(panel, '50%').isVisible()) &&
        (await meter.evaluate((el) => el.value === 1 && el.max === 2)),
      '只计一个完成项，进度文本、比例与进度条均一致',
    )
    check(
      'W19-112',
      (await exact(steps.locator('li.done[value="1"]'), '核对输入').isVisible()) &&
        (await exact(steps.locator('li.done'), '✓').isVisible()),
      '完成项原始编号与内容、勾选标志相符',
    )
  } else {
    check(
      'FE8.Rust.H088.steps.gap',
      next.plan === null && !(await panel.locator('.plan-steps,progress').count()),
      '已送达合成阶段通知，H088 仍为空。不计含阶段数据支持',
    )
  }
  await goals(page, activate, panel)
}

async function run(page, writes, activate) {
  page.on('websocket', (socket) =>
    socket.on('framereceived', ({ payload }) => {
      const frame = JSON.parse(payload)
      if (frame.type === 'targets.changed') versions = frame.targets
    }),
  )
  page.on('request', (request) => {
    if (request.url().startsWith(api)) requests.push(request.url().split('?')[0])
  })
  await page.goto(origin)
  const [index] = await Promise.all([
    page.waitForResponse(api + 'targets'),
    login(page, 'admin', password, activate),
  ])
  target = (await index.json()).items[0].id
  base = api + 'targets/' + encodeURIComponent(target)
  const row = page.locator('.thread-entry').filter({ has: exact(page, 'alpha current') })
  await row.waitFor()
  id = await row.getAttribute('data-thread-id')
  path = base + '/threads/' + encodeURIComponent(id)
  const [transcript, limits] = await Promise.all([
    page.waitForResponse((r) => r.url().startsWith(path + '/transcript?')),
    page.waitForResponse((r) => r.url() === base + '/limits'),
    activate(row),
  ])
  const data = await transcript.json()
  epoch = data.epoch
  await exact(page.locator('.transcript'), 'alpha paired message').waitFor()
  check(
    'FE8.attached',
    !!epoch && data.targetId === target && data.threadId === id,
    '固定临时账户、已接入会话与连接代次',
  )
  await quota(page, activate, limits)
  await plans(page, activate)
  await children(page, activate)
  await models(page, activate)
  await account(page, activate)
  check(
    'FE8.actions',
    !requests.includes(base + '/account') &&
      operations.length === (python ? 4 : 0) &&
      writes.filter((url) => url === path + '/settings' || url === path + '/goal').length ===
        operations.length,
    '仅允许显式暂停创建、清除合成目标及后续模型和命名权限两次设置，未发起任何轮次或批准',
  )
}

async function quota(page, activate, res) {
  const control = page.locator('.session-status-bar .quota-control')
  if (!python) {
    const limits = await res.json()
    check(
      'FE8.Rust.limits.gap',
      res.ok() &&
        res.headers()['x-rc-stub'] === 'true' &&
        limits.available === false &&
        limits.updatedAt === 0 &&
        limits.items.length === 0 &&
        !(await control.count()),
      '额度占位返回 available=false、items=[]、updatedAt=0，不显示虚构余额',
    )
    return
  }
  await control.waitFor()
  const data = await res.json()
  check(
    'W20-052',
    res.ok() &&
      res.request().method() === 'GET' &&
      data.available &&
      data.items.length === 1 &&
      (await control.innerText()).includes('75% · 60%'),
    '按已选目标只读额度，展示剩余百分比',
  )
  check(
    'W20-055',
    data.items[0].windows.map((w) => w.usedPercent).join() === '25,40' &&
      data.items[0].windows.map((w) => w.kind).join() === 'primary,secondary',
    '保留两个真实额度窗口和顺序',
  )
  await activate(control)
  const view = dialog(page, '账户额度')
  await view.waitFor()
  check(
    narrow ? 'W20-043' : 'W20-042',
    (await exact(view, '配对额度').isVisible()) && (await view.locator('.quota-detail-window').count()) === 2,
    '从当前会话打开只读额度，两个窗口均可见',
  )
  check(
    'W20-107',
    (await exact(view, '5 小时 · 剩余 75%').isVisible()) &&
      (await exact(view, '7 天 · 剩余 60%').isVisible()),
    '由合成用量核对两窗剩余百分比和时长',
  )
  for (const [name, amount] of [
    ['配对额度 5 小时 剩余额度', 75],
    ['配对额度 7 天 剩余额度', 60],
  ]) {
    const bar = view.getByRole('progressbar', { name, exact: true })
    check(
      'W20-108.' + amount,
      await bar.evaluate((el, value) => el.max === 100 && el.value === value, amount),
      '有名称的进度条与原生用量换算相符',
    )
  }
  if (!narrow) {
    const bounds = await view.getByRole('heading', { name: '账户额度' }).boundingBox()
    await page.mouse.move(bounds.x + bounds.width / 2, bounds.y + bounds.height / 2)
    await page.mouse.down()
    await page.mouse.move(4, 4, { steps: 4 })
    await page.mouse.up()
    check(
      'W20-123',
      (await view.isVisible()) && (await exact(view, '5 小时 · 剩余 75%').isVisible()),
      '主指针从详情内拖到遮罩再松开，未关闭详情，也未改变额度',
    )
  }
  await activate(button(view, '关闭额度详情'))
  await view.waitFor({ state: 'detached' })
  check(
    narrow ? 'W20-117' : 'W20-116',
    (await control.isVisible()) && !operations.length,
    '关闭额度详情未触发后续轮次或设置写入',
  )
  if (narrow) {
    await activate(control)
    await view.waitFor()
    await page.touchscreen.tap(4, 4)
    await view.waitFor({ state: 'detached' })
    check(
      'W20-122',
      (await control.getAttribute('title')) === '额度 75% · 60%' && !operations.length,
      '触摸在遮罩起止后关闭额度窗，原始双窗余额不变',
    )
  }
}

async function goals(page, activate, panel) {
  const available = await details(page, activate, button(panel, '创建或执行'), 'goal')
  const view = dialog(page, '任务目标')
  const create = button(view, '创建目标')
  if (!python) {
    await view.getByText(/当前后台暂时无法提供目标信息/).waitFor()
    check(
      'W19-193',
      available.goal === null &&
        !(await create.count()) &&
        !(await button(view, '编辑目标').count()) &&
        !operations.length,
      'H088 无目标能力，提示刷新并隐藏创建和修改操作',
    )
  } else {
    await create.waitFor()
    check(
      'W19-194',
      available.goal?.goal === null &&
        available.goal.creationModes === true &&
        (await exact(view, '希望 Codex 达成什么结果？').isVisible()) &&
        (await view.locator('.task-sample').isVisible()),
      '目标分区明确为空并支持创建模式，显示跨轮说明、示例和创建入口',
    )
    await activate(create)
    const text = field(view, '目标内容')
    const paused = button(view, '仅创建目标')
    const start = button(view, '创建并开始')
    check(
      'W19-225',
      (await text.isEditable()) &&
        !(await text.inputValue()) &&
        (await paused.isDisabled()) &&
        (await start.isDisabled()),
      '空白目标不能提交任何创建模式',
    )
    check(
      'W19-240',
      (await paused.isVisible()) &&
        (await start.isVisible()) &&
        (await view.getByText(/开始执行会消耗额度。若 2 秒后仍未开工/).isVisible()) &&
        (await view.getByText(/选择「仅创建目标」会保存为暂停状态/).isVisible()),
      '两种目标创建入口独立显示，说明暂停、额度消耗和两秒核对限制',
    )
    await text.fill(objective)
    const prevented = await view.locator('form').evaluate(async (form) => {
      let submitEvent
      form.addEventListener('submit', (event) => (submitEvent = event), { once: true })
      form.requestSubmit()
      await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))
      return submitEvent?.defaultPrevented === true
    })
    check(
      'W19-241',
      !operations.length &&
        (await text.inputValue()) === objective &&
        (await paused.getAttribute('type')) === 'button' &&
        (await start.getAttribute('type')) === 'button' &&
        prevented,
      '表单默认提交不选择创建方式，两按钮均须明确操作',
    )
    check(
      'FE8.no-start',
      available.thread.activeTurnId === 'synthetic-turn' &&
        available.thread.status === 'active' &&
        !operations.length,
      '原生轮次仍在执行，不提交开始操作',
    )
    check(
      'W19-243',
      (await exact(view, '请等会话空闲后再开始。').isVisible()) &&
        (await paused.isEnabled()) &&
        (await start.isDisabled()) &&
        !operations.length,
      '当前轮次仍活跃，只允许创建暂停目标，输入期间无写入',
    )
    const [updated] = await Promise.all([
      page.waitForResponse(path + '/details?section=goal'),
      change(
        page,
        activate,
        paused,
        'goal',
        { change: 'create', creationMode: 'paused', objective },
        'W19-257',
      ),
    ])
    const goal = (await updated.json()).goal.goal
    await exact(view, '已暂停').waitFor()
    check(
      'W19-200',
      goal.status === 'paused' &&
        goal.updatedAt === 100 &&
        !!goal.revision &&
        goal.objective === objective &&
        (await exact(view, objective).isVisible()) &&
        (await button(view, '恢复目标').isVisible()),
      '复查原生暂停状态、目标原文、版本及可用动作',
    )
    await activate(button(view, '清除目标'))
    await activate(button(view, '取消'))
    check(
      'W19-250',
      operations.length === 1 &&
        (await exact(view, objective).isVisible()) &&
        !(await button(view, '确认清除目标').count()),
      '取消清除只退回已暂停目标，未提交第二次写入',
    )
    await activate(button(view, '清除目标'))
    const [empty] = await Promise.all([
      page.waitForResponse(path + '/details?section=goal'),
      change(
        page,
        activate,
        button(view, '确认清除目标'),
        'goal',
        { change: 'clear', expectedUpdatedAt: 100, expectedRevision: goal.revision },
        'W19-263',
      ),
    ])
    await create.waitFor()
    check(
      'W19-263.read',
      (await empty.json()).goal.goal === null &&
        !(await exact(view, objective).count()) &&
        (await exact(page.locator('.transcript'), 'alpha paired message stage').isVisible()),
      '明确清除合成目标后重新确认空值并保留原对话',
    )
  }
  if (narrow) await page.touchscreen.tap(4, 4)
  else await page.mouse.click(4, 4)
  await view.waitFor({ state: 'detached' })
  check(
    'W19-068',
    !(await panel.count()) && operations.length === (python ? 2 : 0),
    '同一主指针轻点目标遮罩关闭，不再提交目标写入',
  )
}
async function models(page, activate) {
  const trigger = page.getByRole('button', { name: /^模型与权限：/ })
  const strength = page.getByRole('button', { name: /^推理强度：/ })
  const view = dialog(page, '模型与权限设置')
  const model = view.getByRole('combobox', { name: '模型', exact: true })
  const effort = view.getByRole('combobox', { name: '推理强度', exact: true })
  const profile = view.getByRole('combobox', { name: '后续轮次权限模式', exact: true })
  const apply = button(view, '应用模型')
  const policy = button(view, '应用权限模式')
  const open = async (entry) => {
    const begin = requests.length
    const both = await Promise.all([
      page.waitForResponse(path + '/models'),
      page.waitForResponse(path + '/permission-profiles'),
      activate(entry),
    ])
    await view.waitFor()
    await exact(view, '读取原生配置…').waitFor({ state: 'detached' })
    if (python) {
      const follow = requests.slice(begin)
      check(
        'FE8.pending.' + operations.length,
        follow.filter((u) => u === base + '/pending').length >= 2 &&
          follow.lastIndexOf(base + '/pending') >
            Math.max(follow.indexOf(path + '/models'), follow.indexOf(path + '/permission-profiles')),
        '两个目录均读取完毕后已发起同目标待交互索引复查',
      )
    }
    return both
  }
  const [catalog, profiles] = await open(trigger)
  const catalogBody = await catalog.json()
  const profilesBody = await profiles.json()
  check(
    'W20-177',
    profilesBody.current === null &&
      (await exact(view, '当前权限模式：未知').isVisible()) &&
      (await profile.inputValue()) === '',
    '未返回当前命名权限时显示未知，不自动选中目录项',
  )
  if (narrow) {
    const contained = await view.evaluate((el) => {
      const box = el.getBoundingClientRect(),
        parent = el.parentElement.getBoundingClientRect()
      const controls = Array.from(el.querySelectorAll('select'))
      return (
        box.left >= parent.left &&
        box.right <= parent.right + 1 &&
        box.width <= 30 * parseFloat(getComputedStyle(document.documentElement).fontSize) + 1 &&
        controls.length === 3 &&
        controls.every(
          (control) =>
            getComputedStyle(control).fontSize === '16px' &&
            Math.abs(
              control.getBoundingClientRect().width - control.parentElement.getBoundingClientRect().width,
            ) < 1,
        )
      )
    })
    check('W20-139', contained, '手机窗口不超过遮罩宽度与 30rem，三个下拉框均使用 16px 字号并铺满标签')
  }
  if (!python) {
    check(
      'FE8.Rust.catalog.gap',
      [catalog, profiles].every((res) => res.ok() && res.headers()['x-rc-stub'] === 'true') &&
        catalogBody.available === false &&
        catalogBody.items.length === 0 &&
        catalogBody.provider === null &&
        profilesBody.items.length === 0 &&
        profilesBody.current === null &&
        (await model.isDisabled()) &&
        (await effort.isDisabled()) &&
        (await profile.isDisabled()) &&
        (await apply.isDisabled()) &&
        (await policy.isDisabled()) &&
        !operations.length,
      '两个目录均为占位空表，模型 available=false、provider=null，权限 current=null。选择器与两个写入按钮不可用',
    )
    const alerts = view.locator('.error')
    check(
      'W20-135',
      (await alerts.count()) === 2 &&
        (await alerts.allTextContents()).every((message) => message === '当前服务暂不支持此操作。'),
      '两个占位接口均由适配器转为不支持，模型和权限各自保留错误提示',
    )
    await activate(button(view, '关闭模型与权限设置'))
    return
  }
  const items = catalogBody.items
  const profilesList = profilesBody.items
  check(
    narrow ? 'W20-031' : 'W20-030',
    (await model.inputValue()) === 'demo' &&
      (await effort.inputValue()) === 'low' &&
      (await view.evaluate((el) => el.contains(document.activeElement))),
    '点击模型入口后从当前会话初始化模型和强度，焦点进入设置窗',
  )
  check(
    'W20-131',
    catalog.ok() &&
      catalogBody.available === true &&
      catalogBody.provider === 'fixture' &&
      catalog.request().method() === 'GET' &&
      items.map((x) => x.model).join() === 'demo,demo-next' &&
      (await model.locator('option').count()) === 3 &&
      (await model.locator('option[value=hidden]').count()) === 0,
    '按 fixture 提供方合并两页，仅显示两个非隐藏模型。原生游标在夹具末尾核对',
  )
  check(
    'W20-132',
    profiles.ok() &&
      profiles.request().method() === 'GET' &&
      profilesList.map((x) => x.id).join() === 'restricted,fixture-next' &&
      !profilesList[0].allowed &&
      profilesList[1].allowed &&
      (await profile.locator('option[value=restricted]').isDisabled()) &&
      (await profile.locator('option[value=fixture-next]').isEnabled()),
    '命名配置保留每项允许标记，受限项禁用，原生工作目录与分页在夹具末尾核对',
  )
  await model.selectOption('demo-next')
  check(
    'W20-150',
    (await model.inputValue()) === 'demo-next' &&
      (await effort.inputValue()) === 'medium' &&
      (await model.locator(':checked').innerText()) === 'Next',
    '切换到第二页的模型后预选其支持的默认强度',
  )
  await effort.selectOption('high')
  check(
    'W20-155',
    (await effort.inputValue()) === 'high' && (await apply.isEnabled()) && operations.length === 2,
    '本地选择支持的推理强度，明确应用前未更改设置',
  )
  await change(
    page,
    activate,
    apply,
    'settings',
    { model: 'demo-next', effort: 'high' },
    narrow ? 'W20-190' : 'W20-189',
  )
  await view.waitFor({ state: 'detached' })
  await button(page, '模型与权限：demo-next').waitFor()
  check(
    'W20-199',
    (await button(page, '推理强度：high').isVisible()) && operations.length === 3,
    '会话确认更新模型和推理强度，未发送其他设置。原生字段末尾复核',
  )
  await open(strength)
  check(
    narrow ? 'W20-035' : 'W20-034',
    (await model.inputValue()) === 'demo-next' &&
      (await effort.inputValue()) === 'high' &&
      (await policy.isDisabled()),
    '从强度入口重开只显示已确认设置，尚未选择权限时不可应用',
  )
  await profile.selectOption('fixture-next')
  check(
    'W20-178',
    (await profile.inputValue()) === 'fixture-next' && (await policy.isEnabled()) && operations.length === 3,
    '仅选择允许的命名配置，应用前未写入',
  )
  await change(
    page,
    activate,
    policy,
    'permissions',
    { permissions: 'fixture-next' },
    narrow ? 'W20-194' : 'W20-193',
  )
  await view.waitFor({ state: 'detached' })
  const changed = page.locator('.session-status-bar [aria-label="权限 fixture-next，选择权限模式"]')
  await changed.waitFor({ state: 'attached' })
  check(
    'W20-200',
    operations.length === 4 && (await changed.getAttribute('title')) === '权限 fixture-next',
    '命名配置更新后重新显示原生状态，夹具末尾核对重新读取目录及写入字段',
  )
}
async function account(page, activate) {
  const quota = dialog(page, '账户额度')
  if (python) {
    await activate(page.locator('.quota-control'))
    await quota.waitFor()
    check('FE8.quota.live', await exact(quota, '配对额度').isVisible(), '账号变化前仍可查原目标额度')
  }
  check('FE8.online', versions?.[target]?.epoch === epoch, '账户变化前，工作台订阅与正文代次一致')
  await signal('account')
  const row = page.locator('.thread-entry').filter({ has: exact(page, 'alpha current') })
  const current = exact(page.locator('.transcript'), 'alpha paired message stage')
  await current.waitFor({ state: 'detached' })
  await quota.waitFor({ state: 'detached' })
  await row.waitFor({ state: 'detached' })
  check(
    'FE8.account',
    !!versions && !versions[target] && !(await current.count()) && !(await row.count()),
    '原生账户发生变化，原目标退出在线目录，旧会话正文和目录行卸载',
  )
  check(
    python ? 'W20-067' : 'FE8.Rust.quota.retired',
    !(await quota.count()) &&
      !(await page.locator('.quota-control').count()) &&
      !(await exact(page, '配对额度').count()),
    '原目标代次退出后无旧额度按钮、弹窗或值',
  )
}

async function children(page, activate) {
  const before = operations.length
  await activate(button(page, '当前会话更多操作'))
  const menu = dialog(page, '会话管理')
  const common = menu.getByRole('region', { name: '常用操作', exact: true })
  const data = await details(page, activate, button(common, '子智能体'), 'children')
  const view = dialog(page, '子智能体')
  await view.waitFor()
  check(
    narrow ? 'W19-015' : 'W19-012',
    !(await menu.count()) && data.goal === null && data.plan === null,
    '从常用操作单独读取子智能体分区，未保留底层菜单',
  )
  check(
    'W19-045',
    (await view.getByRole('heading', { name: '子智能体' }).isVisible()) &&
      (await exact(view, 'alpha current').isVisible()) &&
      data.thread.attached,
    '分区与已接入父会话标题相符，H088 内外会话、目标与代次已核对',
  )
  const unavailable = exact(view, '当前后台无法提供子智能体信息。')
  const empty = exact(view, '暂无子智能体。分派任务后可查看状态和只读对话。')
  if (python) {
    await empty.waitFor()
    check(
      'W19-078',
      data.children?.items.length === 0 && !data.children.more && !(await unavailable.count()),
      '已核验的空子列表显示暂无子智能体和只读说明',
    )
    const update = await details(page, activate, button(view, '刷新'), 'children', 'children-refresh')
    const entry = view.locator('.agent-row')
    await entry.waitFor()
    const child = update.children.items[0]
    check(
      'W19-048',
      update.children.items.length === 1 &&
        child.parentId === id &&
        child.status === 'systemError' &&
        (await exact(view, '当前智能体 · 1').isVisible()) &&
        (await exact(view, '0 个活跃').isVisible()),
      '刷新只接收原生派生子项，过滤无派生关系的另一行，异常项不计入活跃数量',
    )
    const url =
      path + '/children/' + encodeURIComponent(child.id) + '/transcript?epoch=' + encodeURIComponent(epoch)
    const [read] = await Promise.all([page.waitForResponse(url), activate(entry)])
    const pageData = await read.json()
    await exact(view, '只读对话').waitFor()
    check(
      'W19-091',
      read.ok() &&
        read.request().method() === 'GET' &&
        pageData.epoch === epoch &&
        pageData.targetId === target &&
        pageData.threadId === child.id &&
        (await exact(view, '合成子项').isVisible()) &&
        (await exact(page.locator('.chat-heading'), 'alpha current').isVisible()),
      'H084 按父项、异常子项和当前代次读取，显示只读标签，未切换主会话',
    )
    await exact(view, '暂无可显示的消息').waitFor()
    check(
      'W19-096',
      pageData.turns.length === 0 &&
        pageData.nextCursor === null &&
        !(await view.locator('textarea').count()),
      '子对话读完后显示空提示，不提供子项输入框',
    )
    const reads = requests.filter((url) => url === path + '/details').length
    await activate(button(view, '返回子智能体'))
    await entry.waitFor()
    check(
      'W19-103',
      !(await exact(view, '只读对话').count()) &&
        requests.filter((url) => url === path + '/details').length === reads,
      '从子对话回到已核验的父项列表，不重复读取列表',
    )
  } else {
    await unavailable.waitFor()
    check(
      'W19-077',
      data.children === null && !(await empty.count()) && !(await view.locator('.agent-row').count()),
      'H088 未提供子项能力，单独提示当前后台不可用，未误报为空集合',
    )
  }
  if (narrow) await page.touchscreen.tap(4, 4)
  else await page.mouse.click(4, 4)
  await view.waitFor({ state: 'detached' })
  check(
    'W19-069',
    operations.length === before && !(await menu.count()),
    '点击遮罩退出子项列表，未新增写入或回到底层菜单',
  )
}

await pair(() => fixture(narrow, run, permit))
