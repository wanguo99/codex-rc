// The browser only receives synthetic variants of its own authenticated
// snapshot. None of these variants is sent to a service or to a native client.
import assert from 'node:assert/strict'
import { api, check, fixture, login, mode, narrow, origin, pair, password } from './registry_fixture.mjs'
import { readerAccess } from './reader_fixture.mjs'
import { until } from './interaction_pair.mjs'

const { select, permit } = readerAccess()
function watch() {
  window.WebSocket = new Proxy(window.WebSocket, {
    construct(Native, args) {
      if (args[0] !== 'wss://' + location.host + '/api/v2/events') throw Error('unexpected socket')
      const socket = new Native(...args)
      const state = (window.liveProbe = { selected: [], resets: [] })
      const send = socket.send.bind(socket)
      socket.send = (data) => {
        const frame = JSON.parse(data)
        if (frame.type === 'transcript.subscribe') state.selected.push(frame)
        send(data)
      }
      socket.addEventListener('message', (event) => {
        if (!event.isTrusted) return
        const frame = JSON.parse(event.data)
        if (frame.type === 'targets.changed') state.ordered = frame.transcriptRecoveryV1 === true
        if (frame.type !== 'transcript.live' || !frame.reset) return
        state.resets.push(frame.subscription)
        state.frame = frame
        state.seq = frame.seq
      })
      state.deliver = (frame) =>
        socket.dispatchEvent(new MessageEvent('message', { data: JSON.stringify(frame) }))
      return socket
    },
  })
}

function variation({ change, marker, summary, reason, imageLines, collaboration }) {
  const state = window.liveProbe
  const frame = structuredClone(state.frame)
  const turn = frame.turns.find((t) => t.id === 'synthetic-turn')
  const item = turn.items.find((i) => i.id === 'answer')
  if (!item?.text || frame.subscription !== state.selected.at(-1).subscription) throw Error('Missing reset')
  if (summary === 'only' || summary === 'wrong-seq') {
    const text = summary === 'only' ? 'Metadata delivered' : 'Metadata rejected'
    Object.assign(frame, {
      reset: false,
      resetReason: null,
      seq: summary === 'only' ? state.seq : state.seq + 1,
      baseSeq: state.seq,
      turns: [],
      activity: { turnId: turn.id, items: [{ id: 'meta', type: 'commandExecution', text }] },
    })
    state.deliver(frame)
    return
  }
  frame.reset = !!reason
  if (state.ordered) {
    frame.baseSeq = reason ? null : state.seq
    frame.seq = ++state.seq
    frame.resetReason = reason
  }
  Object.assign(turn, change)
  if (imageLines) item.imageLines = imageLines
  if (collaboration) frame.collaboration = collaboration
  item.text += marker
  if (summary) {
    const kinds = ['commandExecution', 'fileChange', 'plan', 'mcpToolCall']
    const block = '😀'.repeat(3000)
    frame.activity = {
      turnId: turn.id,
      items: Array.from({ length: summary === 'count' ? 9 : 8 }, (_, i) => ({
        id: 'observation-' + i,
        type: kinds[i % 4],
        status: 'completed',
        text: i ? 'Synthetic' : block + (summary === 'text' ? 'x' : ''),
        output: i ? '' : block + (summary === 'output' ? 'x' : ''),
      })),
    }
  }
  state.deliver(frame)
}

async function run(page, writes, activate) {
  const sockets = []
  page.on('websocket', (socket) => sockets.push(socket))
  await page.addInitScript(watch)
  const targets = page.waitForResponse(api + 'targets')
  await page.goto(origin)
  await login(page, 'admin', password, activate)
  const target = (await (await targets).json()).items[0]
  const row = page.locator('.thread-entry').filter({ has: page.getByText('alpha current', { exact: true }) })
  const thread = await row.getAttribute('data-thread-id')
  const path = select(api + 'targets/' + encodeURIComponent(target.id), thread)
  const read = page.waitForResponse((r) => r.ok() && r.url().startsWith(path + '/transcript?'))
  await activate(row.locator('.thread-row'))
  const data = await (await read).json()
  const chat = page.locator('.chat .transcript')
  const original = 'alpha paired message'
  await chat.getByText(original, { exact: true }).waitFor()
  const draft = page.getByLabel('会话消息输入', { exact: true })
  await draft.fill('unsubmitted')
  const next = () =>
    page.evaluate(() => {
      const { selected, resets, frame, ordered } = window.liveProbe
      const current = selected.at(-1)
      if (current && current.subscription === resets.at(-1))
        return {
          current,
          ordered,
          count: selected.length,
          scope: [frame.targetId, frame.epoch, frame.threadId],
        }
    })
  const scope = { target: target.id, epoch: data.epoch, threadId: thread }
  async function verified() {
    const reset = await until(next)
    assert.deepEqual(reset.current.scope, scope)
    assert.deepEqual(reset.scope, [target.id, data.epoch, thread])
    assert.equal(reset.ordered, mode === 'python')
    return reset
  }
  let live = await verified()
  const toggle = chat.getByRole('switch', { name: '实时执行记录' })
  const enabled = async (value) => {
    const before = live
    await activate(toggle)
    await until(async () => (await next())?.count > before.count)
    live = await verified()
    check(
      value ? 'W22-010' : 'W22-011',
      live.count === before.count + 1 &&
        live.current.subscription > before.current.subscription &&
        (value ? live.current.activity === true : !Object.hasOwn(live.current, 'activity')) &&
        (await toggle.getAttribute('aria-checked')) === String(value) &&
        (value || !(await chat.locator('.activity-body-inline').count())),
      value
        ? '当前目标切换实时执行，实发同代次同会话新序号且 activity 为真，新订阅收到真实有限快照'
        : '关闭开关后面板已撤下，实发新订阅未携带 activity，原会话正文订阅仍有效',
    )
  }
  let suffix = ''
  const accept = async (change, extra = {}) => {
    suffix += ' ok'
    await page.evaluate(variation, { change, marker: suffix, ...extra })
    await chat.getByText(original + suffix, { exact: true }).waitFor()
    assert.equal((await next())?.count, live.count)
  }
  const reject = async (change, extra = {}) => {
    const before = live
    await page.evaluate(variation, { change, marker: ' invalid', ...extra })
    await until(async () => (await next())?.count > before.count)
    live = await verified()
    assert.equal(live.count, before.count + 1)
    assert.ok(live.current.subscription > before.current.subscription)
    assert.equal(live.current.activity, before.current.activity)
    assert.equal(await chat.getByText(/paired message invalid/).count(), 0)
    assert.equal(await draft.inputValue(), 'unsubmitted')
  }
  await enabled(true)
  if (live.ordered) {
    await page.evaluate(variation, { summary: 'only' })
    await chat.getByText('Metadata delivered', { exact: true }).waitFor()
    assert.equal((await next())?.count, live.count)
    await reject({}, { summary: 'wrong-seq' })
    check(
      'W22-057',
      sockets.length === 1 &&
        !(await chat.getByText('Metadata rejected').count()) &&
        (await chat.getByText(original, { exact: true }).count()) === 1,
      '协商恢复后的本页帧仅带执行项，同序同基准时执行面板更新且正文不变，错误递增序号触发一次同范围重订',
    )
  }
  await accept({}, { summary: 'max' })
  for (const kind of ['count', 'text', 'output']) await reject({}, { summary: kind })
  check(
    'W22-067',
    sockets.length === 1,
    '基于真实订阅仅向页面交付 8 项四类摘要，正文、输出各 6000 个 UTF-16 单元时同帧正文抵达。第 9 项、正文或输出多一个单元均仅重订一次并实收同范围快照',
  )
  await enabled(false)
  if (live.ordered) {
    for (const reason of ['gap', 'reattach']) {
      await accept({}, { reason })
      check(
        reason === 'gap' ? 'W22-053' : 'W22-054',
        sockets.length === 1,
        '收到真实流号后仅向本页交付连续序号、无前驱的 ' +
          reason +
          ' 完整快照，看到新增正文，未重订。原因值另由适配器断言',
      )
    }
  } else {
    check('FE1.stream.compatible', mode === 'rust', '未协商顺序恢复，只验证基本快照，不推断原因字段')
  }
  await accept({}, { imageLines: Array.from({ length: 10 }, (_, i) => i) })
  for (const imageLines of [[-1], [2 ** 53], Array.from({ length: 11 }, (_, i) => i)])
    await reject({}, { imageLines })
  check(
    'W22-064',
    sockets.length === 1,
    '仅改本页图片行号，0 到 9 共十项时同帧正文可见；负数、非安全整数和第十一项各触发一次真实重订',
  )
  for (const collaboration of [
    { mode: 'plan', revision: 'a'.repeat(32) },
    { mode: 'default', revision: null },
    { mode: null, revision: null },
    { mode: 'invalid', revision: null },
    { mode: 'plan', revision: 'A'.repeat(32) },
  ])
    await accept({}, { collaboration })
  check(
    'W22-069',
    sockets.length === 1,
    '页面交付合法模式、空模式、未知模式及非法修订，均不破坏正文顺序或触发重订。具体可选字段取舍另由适配器断言',
  )
  await accept({
    startedAt: null,
    completedAt: null,
    durationMs: null,
    actualModel: null,
    hasActivity: false,
  })
  await accept({
    startedAt: 1,
    completedAt: 2,
    durationMs: 1000,
    actualModel: 'synthetic',
    hasActivity: true,
  })
  for (const change of [
    { startedAt: 0.1 },
    { completedAt: 2 ** 53 },
    { durationMs: '1000' },
    { actualModel: 8 },
    { hasActivity: 1 },
  ])
    await reject(change)
  check(
    'W22-059',
    sockets.length === 1,
    '同范围页面变体接受空和正常轮次元数据，开始、结束、时长、模型和活动标志各自非法时拒绝同帧正文，每次只重订一次并实收同范围快照',
  )
  const retry = page.locator('.composer .retrying')
  for (const retryProgress of [null, '', '1/2', '12345/54321']) {
    await accept({ retryProgress })
    if (retryProgress === null) assert.equal(await retry.count(), 0)
    else assert.equal((await retry.innerText()).trim(), ('Reconnecting… ' + retryProgress).trim())
  }
  for (const retryProgress of ['123456/1', '1/123456', '1/', false]) await reject({ retryProgress })
  check(
    'W22-061',
    sockets.length === 1,
    '仅改本页重试字段核对空值、空串、1 位及 5 位进度的显示。两侧分别超限、缺段及布尔值均只触发一次真实重订',
  )
  const failureMessage = '😀'.repeat(4096)
  await reject({ failureMessage: failureMessage + 'x' })
  await accept({ status: 'failed', failureMessage })
  check(
    'W22-060',
    (await chat.locator('.turn-failure').textContent()) === failureMessage &&
      (await draft.inputValue()) === 'unsubmitted' &&
      sockets.length === 1 &&
      !writes.some((url) => url.endsWith('/messages') || url.endsWith('/responses')),
    '真实订阅后的受控页面帧，4097 码点先触发同范围重订，4096 个双单元字符完整显示，输入未改变，无消息或答复',
  )
}
await pair(() => fixture(narrow, run, permit))
