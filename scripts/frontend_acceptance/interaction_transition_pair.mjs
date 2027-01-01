// All H070/H091 and control data originate at the real, loopback service.
// Hold a response only after the browser has read it. No H092 route is armed.
import assert from 'node:assert/strict'
import { isDeepStrictEqual as same } from 'node:util'
import { setTimeout as wait } from 'node:timers/promises'
import { api, narrow, button, check, pair } from './registry_fixture.mjs'
import { client, ids, one, until, stage, completeIndex } from './interaction_pair.mjs'
import { switchInline, inline } from './interaction_approvals_pair.mjs'

const variant = process.env.RC_TASK_SCENARIO
const inside = variant === 'inline'
const clean = (p) =>
  !p.armed && !ids.size && !p.outgoing.length && !p.writes.some((r) => r.endsWith('/responses'))
const keys = (index) => one(index.items)?.pendingKeys
const url = (p) => p.path + '/interactions'
const current = (p) => p.streams.at(-1)?.versions?.[p.target]?.revision
const view = (p) => (inside ? p.page.locator('.reader-inline-interaction') : p.dock)
const enabled = (p) => button(view(p), '拒绝')
const question = (p, label) => view(p).getByText('Synthetic ' + label + '?', { exact: true })
const ticks = (p) =>
  p.page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))))

// Start observation before the native marker. Do not issue extra HTTP reads.
function observe(p) {
  const controls = [
    [
      api + 'targets',
      (data) => data.items.some((t) => t.id === p.target && t.manageable && t.connectionState === 'online'),
    ],
    [
      p.base + '/operations?' + new URLSearchParams({ threadId: p.thread }),
      (data) => data.items.every((r) => r.targetId === p.target && r.threadId === p.thread),
    ],
    [
      p.path + '/control',
      (data, expected) =>
        data.epoch === p.epoch &&
        data.targetId === p.target &&
        data.thread.id === p.thread &&
        same([...data.thread.pendingKeys].sort(), [...expected].sort()),
    ],
    [
      url(p),
      (data, expected) =>
        data.epoch === p.epoch &&
        data.targetId === p.target &&
        data.threadId === p.thread &&
        data.attached &&
        data.needsAttention &&
        !data.pendingUncertain &&
        same(data.pending.map((r) => r.key).sort(), [...expected].sort()),
    ],
  ]
  const reads = []
  const inspect = (req) => {
    if (req.method() !== 'GET' || req.headers()['x-rc-device'] !== p.device) return
    const i = controls.findIndex(([endpoint]) => endpoint === req.url())
    if (i >= 0)
      reads.push(
        (async () => {
          const r = await req.response()
          if (r?.ok()) return [i, await r.json()]
        })().catch(() => null),
      )
  }
  p.page.on('request', inspect)
  return async (expected) => {
    try {
      // A complete H070 can remove one DOM entry before the following
      // H091 and control round has even started. Wait for the evidence.
      return await until(async () => {
        const received = (await Promise.all(reads)).filter(Boolean)
        const matches = ([i, data]) => controls[i][1](data, expected)
        if (!controls.every((_, i) => received.some((r) => r[0] === i && matches(r)))) return
        return received.findLast((r) => r[0] === 3 && matches(r))[1].pending
      })
    } finally {
      p.page.off('request', inspect)
    }
  }
}

async function hold(p, count = 1) {
  await p.page.evaluate(
    ({ path, count }) => {
      const native = window.fetch
      const steps = (window.readSteps = [])
      window.fetch = async function (input, options) {
        if (options?.method !== 'GET' || new URL(input, location.href).href !== path)
          return Reflect.apply(native, this, arguments)
        const gate = Promise.withResolvers()
        const step = { signal: options.signal, ready: false, release: gate.resolve, time: performance.now() }
        steps.push(step)
        if (steps.length === count) window.fetch = native
        const reply = await Reflect.apply(native, this, arguments)
        const body = await reply.clone().text()
        step.ready = reply.ok
        await gate.promise
        return new Response(body, { status: reply.status, headers: { 'Content-Type': 'application/json' } })
      }
    },
    { path: url(p), count },
  )
}
const ready = (p, i) => p.page.waitForFunction((i) => window.readSteps[i]?.ready, i)
async function release(p, i) {
  const result = await p.page.evaluate((i) => {
    const step = window.readSteps[i]
    step.release()
    return { cancelled: step.signal?.aborted, at: step.time }
  }, i)
  await ticks(p)
  return result
}
async function empty(p, step) {
  await stage(step)
  await completeIndex(p, (i) => i.items.length === 0)
  await p.dock.waitFor({ state: 'detached' })
  await inline(p).first().waitFor({ state: 'detached' })
  await p.dot.waitFor({ state: 'detached' })
}
async function appear(p, label) {
  const hidden = label === 'hidden'
  if (hidden)
    await p.page.evaluate(() => {
      Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'hidden' })
      document.dispatchEvent(new Event('visibilitychange'))
    })
  await hold(p)
  const round = observe(p)
  const before = p.details.length
  const revision = current(p)
  await stage(label)
  await until(() => current(p) > revision)
  if (hidden) {
    await ticks(p)
    assert.ok(p.details.length === before && !(await p.dock.count()))
    await p.page.evaluate(() => {
      delete document.visibilityState
      document.dispatchEvent(new Event('visibilitychange'))
    })
  }
  await ready(p, 0)
  const index = await completeIndex(p, (i) => one(keys(i)) && one(keys(i)) !== p.first.key)
  const noTitle = !(await p.dock.count()) && (await p.dot.isVisible())
  await release(p, 0)
  await question(p, label).waitFor()
  const request = one(await round(keys(index)))
  check(
    hidden ? 'W18-542' : 'W18-541',
    noTitle &&
      request.key === one(keys(index)) &&
      one(request.questions).question === 'Synthetic ' + label + '?' &&
      clean(p),
    (hidden
      ? '仅模拟页面隐藏与重现，隐藏时待办版本已前进而未拉详情，重现后'
      : '页面可见时合成设备新增待办，') +
      '首轮四项核对完成前不显示临时标题，之后按最新索引展示唯一新题，未答复',
  )
}

async function life(p) {
  if (inside) await switchInline(p)
  await enabled(p).waitFor()
  await completeIndex(p, (i) => one(keys(i)) === p.first.key)
  const original = observe(p)
  await hold(p)
  await ready(p, 0)
  await release(p, 0)
  const previous = current(p)
  const now = p.details.length
  await stage('noise')
  await until(() => current(p) > previous)
  await completeIndex(p, (i) => i.revision > previous && one(keys(i)) === p.first.key)
  await wait(1250)
  const sameRecord = one(await original([p.first.key]))
  check(
    inside ? 'W18-700' : 'W18-638',
    same(sameRecord, p.first) && p.details.length === now && (await enabled(p).isEnabled()) && clean(p),
    '独立原生文本完成事件提高版本，完整索引未换键，保留旧卡。观察 1.25 秒内没有额外详情请求，仅验同组普通版本合并',
  )
  await hold(p, 2)
  await ready(p, 0)
  const old = await p.details.at(-1).json()
  assert.ok(same(one(old.pending), p.first))
  const refresh = observe(p)
  await stage('add')
  const pair = await completeIndex(p, (i) => keys(i)?.length === 2 && keys(i).includes(p.first.key))
  const next = keys(pair).find((k) => k !== p.first.key)
  await until(() => enabled(p).isDisabled())
  const prior = await release(p, 0)
  await ready(p, 1)
  const safe = (await enabled(p).isDisabled()) && !(await question(p, 'add').count()) && clean(p)
  const fresh = await release(p, 1)
  if (inside) await question(p, 'add').waitFor()
  else await p.page.locator('.interaction-stack-preview').waitFor()
  const records = await refresh(keys(pair))
  const nextItem = records.find((r) => r.key === next)
  assert.equal(one(nextItem.questions).question, 'Synthetic add?')
  if (!inside)
    check(
      'W18-639',
      fresh.at > prior.at && fresh.at - prior.at < 3000 && clean(p),
      '待办键由一个变两个，原读取结束后同组不足三秒即重查，真实读取含两个请求',
    )
  check(
    inside ? 'W18-704' : 'W18-643',
    safe && (!inside || prior.cancelled) && records.length === 2 && clean(p),
    inside
      ? '新待办使旧详情信号中止，延后交付旧正文不放开按钮，最新双题实读后才更新'
      : '上一条 H091 仍在途时索引新增一键，放行旧详情仍不能操作，随后四项实读含新题',
  )
  const keep = observe(p)
  await stage('remove')
  await completeIndex(p, (i) => one(keys(i)) === next)
  await question(p, 'add').waitFor()
  await enabled(p).waitFor({ state: 'detached' })
  const remaining = one(await keep([next]))
  check(
    'W18-646',
    remaining?.key === next && clean(p) && !(await p.page.locator('.interaction-stack-preview').count()),
    (inside ? '会话内' : '浮窗') +
      '完整索引单独撤下一项后，真实详情仅余另一条，旧按钮消失。未测已排队答案或已有草稿清理',
  )
  await hold(p)
  await ready(p, 0)
  await empty(p, 'finish')
  const last = await release(p, 0)
  const end = p.details.length
  await wait(3400)
  const stopped =
    last.cancelled &&
    p.details.length === end &&
    !(await p.dock.count()) &&
    !(await inline(p).count()) &&
    clean(p)
  if (inside)
    check(
      'W18-707',
      stopped,
      '末项退场卸载内嵌组件，详情信号取消，旧响应即使延迟交付也未重开，跨下一轮没有新读',
    )
  else assert.ok(stopped)
}
async function run(p) {
  if (variant !== 'appearance') return life(p)
  await empty(p, 'clear')
  await appear(p, 'hidden')
  await empty(p, 'retire')
  await appear(p, 'visible')
  await empty(p, 'end')
  assert.ok(clean(p))
}
await pair(() => client(narrow, run))
