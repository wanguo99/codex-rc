// Read inert observations through the real adapters. No browser-supplied output or task command.
import {
  api,
  mode,
  narrow,
  password,
  origin,
  login,
  fixture,
  pair,
  check,
  button,
} from './registry_fixture.mjs'
import { readerAccess } from './reader_fixture.mjs'
const { select, permit } = readerAccess()
const latest = 'synthetic-turn',
  older = 'recorded'
const query = (r) => new URL(r.url()).searchParams
async function run(page, writes, activate, requireHistory = false) {
  const legacy = mode === 'rust' && !requireHistory
  const selections = []
  const received = Array.from({ length: 5 }, () => Promise.withResolvers())
  page.on('websocket', (s) =>
    s.on('framesent', ({ payload }) => {
      const frame = JSON.parse(payload)
      if (frame.type === 'transcript.subscribe') {
        received[selections.length]?.resolve(frame)
        selections.push(frame)
      }
    }),
  )
  // Firefox can deliver the frame event after Playwright observes the DOM
  // change. Wait for the exact ordinal and keep the final five-frame check.
  async function selection(index) {
    const signal = received[index]
    const timer = setTimeout(() => signal.reject(new Error('Missing transcript subscription')), 5000)
    try {
      return await signal.promise
    } finally {
      clearTimeout(timer)
    }
  }
  const targets = page.waitForResponse(api + 'targets')
  await page.goto(origin)
  const { deviceId } = await login(page, 'admin', password, activate)
  const target = (await (await targets).json()).items[0]
  const base = api + 'targets/' + encodeURIComponent(target.id)
  const row = page.locator('.thread-entry').filter({ has: page.getByText('alpha current', { exact: true }) })
  await row.waitFor()
  const id = await row.getAttribute('data-thread-id')
  const path = select(base, id)
  const items = path + '/items/'
  const pending = base + '/pending'
  const activity = (turn) => path + '/turns/' + turn + '/activity?'
  const requests = [],
    responses = []
  page.on('request', (req) => {
    if (req.url().startsWith(base)) requests.push(req)
  })
  page.on('response', (r) => {
    if (r.url().startsWith(base)) responses.push(r)
  })
  const read = (key) => responses.filter((r) => r.url().startsWith(items + key + '?'))
  const chat = page.locator('.chat .transcript')
  const first = page.waitForResponse((r) => r.url().startsWith(path + '/transcript?'))
  await activate(row.locator('.thread-row'))
  const data = await (await first).json()
  const plan = data.turns[0].items.find((i) => i.id === 'proposal')
  if (legacy) await activate(button(chat, '加载更早消息'))
  await chat.getByText('Earlier note', { exact: true }).waitFor()
  const body = chat.locator('.message.agent').filter({ hasText: 'Reading plan' })
  const oldTool = chat.locator('details.tool-item').filter({ hasText: 'Reading plan' })
  const toggle = chat.getByRole('switch', { name: '实时执行记录' })
  const previous = button(chat, '执行记录')
  const past = chat.locator('.turn-activity:not(.activity-body-inline)')
  const live = chat.locator('.turn-activity.activity-body-inline')
  const scoped = (s) =>
    s?.scope?.target === target.id && s.scope.threadId === id && s.scope.epoch === data.epoch
  check(
    'FE5.outputs.scope',
    data.targetId === target.id &&
      data.threadId === id &&
      !!data.epoch &&
      plan?.id === 'proposal' &&
      plan.text === '## Reading plan\n\n**One local observation**' &&
      selections.length === 1 &&
      scoped(selections[0]),
    '原方案和订阅同一目标、代次与会话，不发送任何指令',
  )
  check(
    'W13-043',
    plan.type === (legacy ? 'plan' : 'agentMessage') &&
      !(await oldTool.count()) &&
      (await body.count()) === 1 &&
      (await body.locator('h2').innerText()) === 'Reading plan' &&
      (await body.locator('strong').innerText()) === 'One local observation' &&
      (await button(body, '复制').isVisible()),
    '保持原生编号与方案正文，单个 Codex 回复气泡提供标题、强调和复制操作',
  )
  const counts = () => requests.filter((r) => r.url().startsWith(items))
  async function confirmed(r) {
    const next = responses.slice(responses.indexOf(r) + 1).find((v) => v.url() === pending)
    if (
      !next?.ok() ||
      next.request().headers()['x-rc-device'] !== deviceId ||
      requests.indexOf(next.request()) <= requests.indexOf(r.request())
    )
      return false
    const index = await next.json()
    return index.targetId === target.id && index.epoch === data.epoch
  }
  const validItem = (r, key, field, offset, turn) => {
    const q = query(r)
    return (
      r.url().startsWith(items + key + '?') &&
      r.request().method() === 'GET' &&
      r.request().headers()['x-rc-device'] === deviceId &&
      q.get('turnId') === turn &&
      q.get('archived') === 'false' &&
      q.get('field') === field &&
      q.get('offset') === String(offset) &&
      !q.has('images')
    )
  }
  const validActivity = (r, turn) =>
    r.url().startsWith(activity(turn)) &&
    query(r).get('limit') === '30' &&
    query(r).get('archived') === 'false' &&
    !query(r).has('cursor') &&
    r.request().headers()['x-rc-device'] === deviceId &&
    r.request().method() === 'GET'
  async function sequence(turn, key, field, expected, start, end, before) {
    const events = counts().slice(before, before + end - start)
    if (events.length !== end - start) return false
    for (const [i, req] of events.entries()) {
      const r = responses.find((r) => r.request() === req)
      const offset = (start + i) * 30000,
        stop = offset + 30000
      if (!r?.ok() || !validItem(r, key, field, offset, turn) || !(await confirmed(r))) return false
      const value = await r.json()
      if (
        value.text !== expected.slice(offset, stop) ||
        value.nextOffset !== (stop < expected.length ? stop : null) ||
        value.totalLength !== expected.length
      )
        return false
      const next = counts()[before + i + 1]
      if (
        next &&
        !requests.slice(requests.indexOf(req) + 1, requests.indexOf(next)).some((v) => v.url() === pending)
      )
        return false
    }
    return true
  }
  function changes(key, path) {
    return Array.from({ length: 430 }, (_, i) => {
      const n = String(i).padStart(3, '0')
      return path
        ? 'folder/' + key + '/' + 'note-'.repeat(12) + n + '.txt'
        : '+ ' + key + ' ' + n + ' ' + 'x'.repeat(64)
    }).join('\n')
  }
  const dialog = page.getByRole('dialog', { name: '输出详情', exact: true })
  const review = (el) => button(el, '查看输出详情')
  const close = button(dialog, '关闭详情')
  const output = (el) => el.locator('.tool-content > pre').last()
  const command = (el) => el.locator('.tool-content > pre').first()
  const diff = async (el) =>
    (await el.locator('.tool-content > .diff-view span').allTextContents()).join('\n')
  const entry = (panel, n) => panel.locator('.tool-item').nth(n)
  const fetch = async (act, match) => {
    const wait = page.waitForResponse(match)
    wait.catch(() => undefined)
    await act()
    return wait
  }
  const reading = page.locator('.workspace.chat-reading')
  const input = page.getByLabel('会话消息输入', { exact: true })
  async function fullScreen(sample) {
    const plain = command(sample)
    const count = counts().length
    await input.waitFor()
    const draft = await input.inputValue()
    await activate(plain)
    await reading.waitFor()
    check(
      'W14-169',
      (await input.isHidden()) &&
        (await plain.innerText()) === 'Previous observation' &&
        (await output(sample).textContent()) === 'Earlier result',
      '点按历史命令普通文本进入全屏阅读，输入区隐藏，记录仍可见',
    )
    await activate(review(sample))
    const text = dialog.getByText('Earlier result', { exact: true })
    await text.waitFor()
    await activate(text)
    await reading.waitFor({ state: 'detached' })
    check(
      'W14-172.exit',
      (await dialog.isVisible()) && (await text.isVisible()) && !(await reading.count()),
      '点按打开的历史输出详情文本仅切换底层布局，详情未关闭',
    )
    await activate(text)
    await reading.waitFor()
    await activate(close)
    await dialog.waitFor({ state: 'hidden' })
    check(
      'W14-172.enter',
      (await reading.isVisible()) && (await input.isHidden()),
      '再次点按详情文本后关闭详情，底层保留全屏阅读',
    )
    await activate(plain)
    await input.waitFor()
    check(
      'W14-170',
      !(await reading.count()) &&
        (await input.inputValue()) === draft &&
        (await plain.isVisible()) &&
        counts().length === count,
      '再次点按历史命令正文退出全屏，输入区和原值恢复，没有重读或写入',
    )
  }
  async function longText(panel, turn, long, files) {
    const active = turn === latest
    for (const [index, key, expected] of [
      [1, active ? 'result' : 'extended', long],
      [2, files, changes(files, true)],
    ]) {
      const el = entry(panel, index)
      const link = button(panel, '加载完整文本').first()
      const text = command(el)
      for (const i of [0, 1]) {
        const before = counts().length
        const r = await fetch(
          () => activate(link),
          (r) => r.url().startsWith(items + key + '?'),
        )
        await text.filter({ hasText: expected.slice(0, (i + 1) * 30000) }).waitFor()
        const success =
          r.ok() &&
          (await sequence(turn, key, 'text', expected, i, i + 1, before)) &&
          counts().length === before + 1 &&
          (await text.textContent()) === expected.slice(0, (i + 1) * 30000)
        check(
          i
            ? (active ? 'W14-111.' : 'W14-112.') + key
            : index === 1
              ? active
                ? 'W14-107'
                : 'W14-108'
              : active
                ? 'W14-109'
                : 'W14-110',
          success && (await button(panel, '加载完整文本').count()) === (index === 1 ? 2 : 1) - i,
          (active ? '实时' : '历史') +
            (index === 1 ? '命令文字' : '文件路径') +
            '按原轮次和项目从偏移 ' +
            i * 30000 +
            ' 读取，复核 H070，' +
            (i ? '末段撤下入口' : '首段替换节选'),
        )
      }
    }
  }
  const history = await fetch(
    () => activate(previous),
    (r) => r.url().startsWith(activity(older)),
  )
  const value = await history.json()
  if (legacy) {
    await past.getByRole('alert').waitFor()
    check(
      'FE5.outputs.history.blocked',
      validActivity(history, older) &&
        history.status() === 422 &&
        value.code === 'NOT_IMPLEMENTED' &&
        !(await past.locator('.tool-item').count()) &&
        !counts().length,
      '历史面板没有可补读的活动项，未为错误页发送 H094',
    )
  } else {
    const sample = entry(past, 0),
      extended = entry(past, 1),
      stored = entry(past, 2)
    await stored.waitFor()
    check(
      'FE5.outputs.history',
      validActivity(history, older) &&
        history.ok() &&
        (await confirmed(history)) &&
        value.items.map((i) => i.id).join() === 'sample,extended,stored' &&
        value.items.slice(1).every((i) => i.truncatedText && i.truncatedOutput) &&
        !counts().length,
      '历史执行页已加载三条记录，截断项在显式操作前不取 H094',
    )
    if (narrow) await fullScreen(sample)
    const more = button(past, '查看完整输出').first()
    const next = button(past, '查看下一段输出')
    const expected = 'observation '.repeat(10000) + 'end of segment'
    const chunk = expected.slice(0, 120000)
    const error = past.locator('.content-truncated .error')
    await activate(more)
    await next.waitFor()
    check(
      'W14-070',
      counts().length === 4 &&
        (await sequence(older, 'extended', 'output', expected, 0, 4, 0)) &&
        (await output(extended).textContent()) === chunk,
      '首次操作串行读取四段共 120000 字符的命令输出，逐页确认 H070 并保留后继入口',
    )
    await activate(next)
    await error.waitFor()
    const bad = read('extended')[4]
    check(
      'W14-077.failed',
      bad.status() === 404 &&
        validItem(bad, 'extended', 'output', 120000, older) &&
        (await output(extended).textContent()) === chunk &&
        (await next.isEnabled()),
      '后继偏移 120000 读取失败，原分段和重试入口仍在',
    )
    await activate(next)
    await output(extended).filter({ hasText: 'end of segment' }).waitFor()
    await next.waitFor({ state: 'detached' })
    check(
      'W14-077.recovered',
      read('extended')[5].url() === bad.url() &&
        (await sequence(older, 'extended', 'output', expected, 4, 5, 5)) &&
        !(await error.count()),
      '手动重读失败段仍用原偏移，成功后移除该项错误',
    )
    check(
      'W14-073',
      (await output(extended).textContent()) === 'end of segment' &&
        (await past.getByText('仅显示当前分段，从偏移 120000 开始。', { exact: true }).isVisible()) &&
        (await button(past, '查看完整输出').count()) === 1,
      '后继段只显示本次内容及原偏移，读到末页撤下对应入口',
    )
    await activate(more)
    await stored.locator('.diff-view').filter({ hasText: 'stored 429' }).waitFor()
    const all = changes('stored', false)
    check(
      'W14-071',
      (await diff(stored)) === all &&
        (await sequence(older, 'stored', 'output', all, 0, 2, 6)) &&
        counts().length === 8,
      '按所选文件变更项目分两页读取差异，仅在完成后整段展示',
    )
    const restored = (await output(extended).textContent()) === value.items[1].output
    await activate(more)
    await next.waitFor()
    check(
      'W14-075',
      restored &&
        (await diff(stored)) === value.items[2].output &&
        (await output(extended).textContent()) === chunk &&
        (await sequence(older, 'extended', 'output', expected, 0, 4, 8)) &&
        counts().length === 12,
      '依次切至文件差异再切回命令，前项均恢复节选，重新打开从 0 开始',
    )
    await longText(past, older, 'Earlier note '.repeat(2400), 'stored')
  }
  await activate(previous)
  await past.waitFor({ state: 'detached' })
  const liveRead = (act) => fetch(act, (r) => r.url().startsWith(activity(latest)))
  const alert = live.getByRole('alert')
  const again = button(live, '重试')
  const calls = () => requests.filter((r) => r.url().startsWith(activity(latest)))
  const initialCount = counts().length
  async function open(key, serial) {
    const r = await liveRead(() => toggle.press(key))
    const value = await r.json()
    await alert.waitFor()
    const n = await selection(serial)
    const prior = live.getByText('Earlier observation', { exact: true })
    if (!legacy) await prior.waitFor()
    check(
      key === 'Space' ? 'W14-005' : 'W14-006',
      validActivity(r, latest) &&
        scoped(n) &&
        n.activity === true &&
        n.subscription > selections[serial - 1].subscription &&
        (await toggle.getAttribute('aria-checked')) === 'true' &&
        (await live.count()) === 1,
      key + ' 打开实时面板，只对当前轮加载并为同一会话追加活动订阅',
    )
    check(
      (legacy ? 'W14-041.' : 'W14-041.scope.') + key,
      (legacy
        ? r.status() === 422 && value.code === 'NOT_IMPLEMENTED'
        : r.status() === 409 && value.code === 'HTTP_409') &&
        !!(await alert.innerText()).trim() &&
        (await again.isEnabled()) &&
        (legacy
          ? !(await live.locator('.tool-item').count())
          : (await prior.isVisible()) && (await live.locator('.tool-item').count()) === 1),
      (legacy ? 'Rust 明确拒绝 H109' : '服务拒绝不匹配的原生轮次') +
        (legacy ? '，错误保留在执行区，没有伪造成功记录' : '，错误保留在执行区，已收到的实时记录仍可见'),
    )
    return r
  }
  async function hide(key, serial) {
    const before = calls().length
    await toggle.press(key)
    await live.waitFor({ state: 'detached' })
    const n = await selection(serial)
    check(
      key === 'Space' ? 'W14-009' : 'W14-010',
      calls().length === before &&
        scoped(n) &&
        !Object.hasOwn(n, 'activity') &&
        n.subscription > selections[serial - 1].subscription &&
        (await toggle.getAttribute('aria-checked')) === 'false' &&
        (await body.count()) === 1,
      key + ' 关闭实时面板，仅撤下执行标记，保留原会话及回复',
    )
  }
  const failed = await open('Enter', 1)
  if (legacy) {
    const r = await liveRead(() => activate(again))
    await alert.waitFor()
    check(
      'W14-042.blocked',
      r.url() === failed.url() &&
        r.status() === 422 &&
        (await r.json()).code === 'NOT_IMPLEMENTED' &&
        (await again.isEnabled()) &&
        !counts().length &&
        calls().length === 2,
      'Rust 重试当前轮无游标执行页同样拒绝，不发 H094',
    )
  } else {
    const pendingReply = Promise.withResolvers(),
      release = Promise.withResolvers()
    let held = false
    await page.route('**/api/v2/targets/**', async (route) => {
      const req = route.request()
      if (
        held ||
        req.method() !== 'GET' ||
        !req.url().startsWith(items + 'result?') ||
        query(req).get('offset') !== '30000' ||
        query(req).get('field') !== 'output'
      )
        return route.fallback()
      held = true
      const response = await route.fetch({ maxRedirects: 0 })
      pendingReply.resolve(response)
      await release.promise
      await route.fulfill({ response })
    })
    const r = await liveRead(() => activate(again))
    const head = await r.json()
    const result = entry(live, 1),
      broken = entry(live, 0),
      file = entry(live, 2)
    await file.waitFor()
    check(
      'W14-042',
      r.url() === failed.url() &&
        r.ok() &&
        (await confirmed(r)) &&
        head.items.map((i) => i.id).join() === 'broken,result,latest' &&
        !(await alert.count()) &&
        calls().length === 2,
      '手动重读同一轮次成功，核对 H070 并卸下首读错误',
    )
    const response = await pendingReply.promise
    const first = read('broken')[0]
    check(
      'W14-065',
      validItem(first, 'broken', 'output', 0, latest) &&
        first.status() === 404 &&
        (await output(broken).textContent()) === head.items[0].output &&
        (await live.getByText(/完整输出读取失败/).isVisible()) &&
        response.ok() &&
        !read('latest').length,
      '首条输出 404 后保留原节选和单项错误，第二条继续，尚未并发读取第三项',
    )
    const view = review(result)
    await activate(view)
    await dialog.waitFor()
    const detail = dialog.locator('pre')
    const before = head.items[1].output
    const full = 'recorded '.repeat(3500) + 'done'
    const focused = (el) => el.evaluate((e) => document.activeElement === e)
    check(
      'W14-129',
      (await detail.textContent()) === before &&
        (await output(result).textContent()) === before &&
        (await focused(close)) &&
        read('result').length === 1,
      '真实第二段响应未释放前，详情与行内保留同一节选，焦点位于关闭按钮',
    )
    release.resolve()
    await detail.filter({ hasText: 'done' }).waitFor()
    check(
      'W14-168',
      (await detail.textContent()) === full &&
        (await output(result).textContent()) === full &&
        (await focused(close)) &&
        read('result').length === 2,
      '同一份补读完成后原位替换详情和行内输出，焦点不动，无额外详情请求',
    )
    await page.keyboard.press('Escape')
    await dialog.waitFor({ state: 'hidden' })
    check(
      'W14-139',
      (await live.isVisible()) && (await toggle.getAttribute('aria-checked')) === 'true',
      'Escape 只关闭输出详情，实时面板保留',
    )
    check('W14-140', await focused(view), '关闭原生详情框后焦点返回对应查看按钮')
    await file.locator('.diff-view').filter({ hasText: 'latest 429' }).waitFor()
    check(
      'W14-062',
      (await sequence(latest, 'result', 'output', full, 0, 2, initialCount + 1)) &&
        (await output(result).textContent()) === full,
      '实时命令输出从 0 和 30000 串行补读，各页 H070 通过后只替换一次',
    )
    const all = changes('latest', false)
    check(
      'W14-063',
      (await sequence(latest, 'latest', 'output', all, 0, 2, initialCount + 3)) &&
        (await diff(file)) === all &&
        counts().length === initialCount + 5,
      '前一条输出完成后按项目串行补读两页文件差异，核对完整差异和代次',
    )
    check(
      'W14-079',
      (await result.locator('.tool-type').innerText()) === '命令执行' &&
        (await command(result).textContent()) === head.items[1].text,
      '命令条目按原生描述显示，未发起命令',
    )
    check('W14-083', (await result.locator('.tool-state').innerText()) === '已完成', '显示完成状态')
    check('W14-089', (await result.getByText('退出码 0', { exact: true }).count()) === 1, '退出码为零仍显示')
    if (narrow) {
      await activate(command(broken))
      check(
        'W14-171',
        !(await reading.count()) &&
          (await input.isVisible()) &&
          (await live.locator('.activity-scroll[tabindex="0"]').count()) === 1,
        '点按可聚焦实时输出区内普通命令文字，聊天输入布局保持原样',
      )
    }
    await longText(live, latest, 'Recorded note '.repeat(2300), 'latest')
  }
  await hide('Space', 2)
  await open('Space', 3)
  await hide('Enter', 4)
  check(
    'W14-013.flags',
    selections.length === 5 &&
      selections.every(
        (s, i) => scoped(s) && (i % 2 === 1 ? s.activity === true : !Object.hasOwn(s, 'activity')),
      ) &&
      calls().length === 3,
    '同一会话四次键盘开关依序刷新订阅，只在展开时附带活动标志',
  )
  check(
    'FE5.outputs.end',
    counts().length === (legacy ? 0 : 25) &&
      writes.every(
        (url) =>
          url === api + 'auth/login' || url === base + '/preferences' || url.startsWith(path + '/reading?'),
      ),
    '本次阅读除登录和阅读偏好外无其他写入，原文请求总数一致',
  )
}
export function activity() {
  return pair(() => fixture(narrow, (page, writes, activate) => run(page, writes, activate, true), permit))
}
if (process.argv[1] === import.meta.filename) await pair(() => fixture(narrow, run, permit))
