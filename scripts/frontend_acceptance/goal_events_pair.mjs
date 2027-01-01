import { check, button } from './registry_fixture.mjs'
import { scope, goals, task, exact, python, ids } from './task_fixture_pair.mjs'
import { signal } from './plan_fixture.mjs'

await task(async (page, activate) => {
  const { path, id, target, epoch } = scope
  const url = path + '/details?section=goal'
  let total = 0
  page.on('request', (req) => {
    if (req.url() === url) total++
  })
  const [result, initial] = await Promise.all([
    goals(page, activate),
    page.waitForResponse(url).then((r) => r.json()),
  ])
  if (!python) return
  const { view, goal } = result
  const usage = view.locator('.progress-body dd').first()
  const refresh = button(view, '刷新')
  const pause = button(view, '暂停目标')
  const count = async (n, v) => total === n && (await usage.innerText()) === String(v) && !ids.length
  const restore = () =>
    page.evaluate(() => window.dispatchEvent(new Event('codex-rc:read-connection-restored')))
  const read = async (action) => {
    const [response] = await Promise.all([page.waitForResponse(url), action()])
    const data = await response.json()
    if (
      !response.ok() ||
      data.threadId !== id ||
      data.thread.id !== id ||
      data.targetId !== target ||
      data.epoch !== epoch
    )
      throw Error('invalid detail')
    return { thread: data.thread, current: data.goal.goal }
  }
  const first = await read(() => signal('replace-turn'))
  await exact(view, '21').waitFor()
  check(
    'W19-599',
    goal.goal.status === 'active' &&
      initial.thread.activeTurnId === 'synthetic-turn' &&
      initial.thread.goalRevision === first.thread.goalRevision &&
      first.thread.activeTurnId === 'synthetic-next' &&
      first.current.revision === goal.goal.revision &&
      first.current.tokensUsed === 21 &&
      (await count(2, 21)),
    '原活动轮直接切换至下一活动轮，合成端未发空闲帧，目标修订不变，补读新统计',
  )
  const end = await read(() => signal('end-turn'))
  await exact(view, '31').waitFor()
  check(
    'W19-598',
    !end.thread.activeTurnId &&
      end.thread.status === 'idle' &&
      end.thread.goalRevision === first.thread.goalRevision &&
      end.current.revision === goal.goal.revision &&
      end.current.tokensUsed === 31 &&
      (await count(3, 31)),
    '原生轮次完成后读到空闲快照，活动轮清空，原目标同修订再次校准统计',
  )
  const double = await read(() => signal('double'))
  await exact(view, '合成修订2').waitFor()
  await page.waitForTimeout(620)
  check(
    'W19-223',
    double.thread.goalRevision === end.thread.goalRevision + 2 &&
      double.current.revision !== end.current.revision &&
      double.current.objective === '合成修订2' &&
      (await count(4, 41)),
    '连续两个原生目标修订合并为一次常规读取，仅显示第二版，后续周期无额外请求',
  )
  const aligned = await read(() => signal('counters'))
  await exact(view, '51').waitFor()
  check(
    'W19-594',
    aligned.current.revision === double.current.revision &&
      aligned.current.updatedAt === 102 &&
      aligned.current.objective === double.current.objective &&
      aligned.current.tokensUsed === 51 &&
      aligned.current.timeUsedSeconds === 13 &&
      (await count(5, 51)),
    '同一修订的原生通知更新两项使用量，H088 同时保留原生读取的正文与时间戳，没有替换写入修订',
  )
  async function hold(run, inspect) {
    const pending = Promise.withResolvers()
    const release = Promise.withResolvers()
    await page.route(
      url,
      async (route) => {
        if (route.request().method() !== 'GET') return route.fallback()
        const response = await route.fetch({ maxRedirects: 0 })
        pending.resolve()
        await release.promise
        await route.fulfill({ response })
      },
      { times: 1 },
    )
    return read(async () => {
      try {
        await run()
        await Promise.race([
          pending.promise,
          page.waitForTimeout(8000).then(() => {
            throw Error('missing read')
          }),
        ])
        await inspect()
      } finally {
        release.resolve()
      }
    })
  }
  let busy = false
  const priority = await hold(
    async () => {
      await restore()
      await signal('priority')
    },
    async () => {
      busy = (await refresh.isDisabled()) && (await pause.isDisabled())
    },
  )
  await exact(view, '合成修订4').waitFor()
  check(
    'W19-605',
    busy &&
      priority.thread.goalRevision === aligned.thread.goalRevision + 1 &&
      priority.current.objective === '合成修订4' &&
      (await count(6, 61)) &&
      (await refresh.isEnabled()),
    '恢复标记后紧接原生目标修订，合并后的单次读取禁用刷新与动作，完成后恢复常规入口',
  )
  let stale = false

  const discarded = await hold(restore, async () => {
    const quiet = (await refresh.isEnabled()) && (await pause.isEnabled())
    await signal('stale')
    await pause.and(view.locator(':disabled')).waitFor()
    stale = quiet && (await refresh.isEnabled())
  })
  await page.waitForTimeout(50)

  const retained = await count(7, 61)
  const fresh = await read(() => Promise.resolve())
  await exact(view, '合成修订6').waitFor()
  check(
    'W19-614',
    stale &&
      retained &&
      discarded.current.tokensUsed === 71 &&
      discarded.current.revision === priority.current.revision &&
      fresh.thread.goalRevision === priority.thread.goalRevision + 1 &&
      fresh.current.objective === '合成修订6' &&
      (await count(8, 81)),
    '静默读在途收到目标修订，回送旧版 71 后仍保留 61，常规读取新版后才显示 81',
  )
})
