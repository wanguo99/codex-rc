// Pause a successful loopback GET before the application consumes it. Never log
// a URL, a command, a thread ID or terminal data. The sink cannot run a shell.
import assert from 'node:assert/strict'
import { api, button, check, narrow } from './registry_fixture.mjs'
import { attach, confirmed, exact, input, manage, probe, until } from './terminal_probe.mjs'
const focused = (loc) => loc.evaluate((el) => el === document.activeElement)
async function install(ctx) {
  const base = api + 'targets/' + encodeURIComponent(ctx.target)
  await ctx.page.evaluate(
    ({ base, auth, target, epoch }) => {
      const send = window.fetch.bind(window)
      let gate
      window.beginRead = (reject) => {
        if (gate) throw Error('Unexpected overlapping reads')
        window.fixtureState.current = { requests: 0, pending: 0, checks: 0, release: false, ok: true }
        gate = { reject }
      }
      window.fetch = async (...args) => {
        const url = new URL(args[0]?.url ?? args[0], location.href).href
        const response = await send(...args)
        const row = window.fixtureState.current
        if (!row || !gate) return response
        if (url === base + '/status') {
          row.requests++
          const value = await response.clone().json()
          row.ok &&=
            response.ok &&
            value.targetId === target &&
            value.binding?.targetId === target &&
            value.binding.sshPlatform !== 'windows' &&
            /^\/[\w./-]+$/.test(value.binding.socketPath)
          await new Promise((resolve) => {
            window.unlockRead = resolve
          })
          delete window.unlockRead
          row.release = true
          if (gate.reject) return Response.json({ ...value, binding: null })
        } else if (row.release && url === base + '/pending') {
          const value = await response.clone().json()
          row.pending++
          row.ok &&= response.ok && value.targetId === target && value.epoch === epoch
        } else if (row.pending && url === auth) {
          const value = await response.clone().json()
          row.checks++
          row.ok &&= response.ok && value.authenticated && value.deviceId === window.fixtureDevice
        }
        return response
      }
      window.finishRead = () => {
        gate = undefined
        return window.fixtureState.current
      }
    },
    { base, auth: api + 'auth/session', target: ctx.target, epoch: ctx.epoch },
  )
}
async function run(ctx) {
  if (!ctx.enabled) return
  const { panel, page, activate } = ctx
  const s = await attach(ctx)
  const key = (name) => button(panel, name)
  const tap = (name) => activate(key(name))
  const control = key('恢复会话')
  const keyboard = panel.locator('.native-input')
  const desktop = panel.locator('.xterm-helper-textarea')
  const chat = page.getByLabel('会话消息输入', { exact: true })
  const error = exact(panel, '无法获取恢复命令，请检查连接后重试。')
  const noClip = () => page.evaluate(() => !window.fixtureState.reads && !window.fixtureState.writes)
  const active = (name) => panel.locator('.terminal-keyboard.' + name).isVisible()
  const selected = (name) =>
    key(name)
      .getAttribute('aria-pressed')
      .then((v) => v === 'true')
  const safe = async () => !s.closed && ctx.streams.length === 1 && ctx.events === 1 && (await confirmed(ctx))
  await install(ctx)
  async function start(reject = false) {
    await page.evaluate((flag) => window.beginRead(flag), reject)
    const [response] = await Promise.all([
      page.waitForResponse(api + 'targets/' + encodeURIComponent(ctx.target) + '/status'),
      activate(control),
    ])
    await page.waitForFunction(() => !!window.unlockRead)
    assert.ok(await control.isDisabled())
    const meta = await response.json()
    assert.ok(meta.binding?.socketPath && meta.targetId === ctx.target)
    return meta.binding.socketPath
  }
  async function finish() {
    await until(() => control.isEnabled())
    return page.evaluate(() => window.finishRead())
  }
  const release = () => page.evaluate(() => window.unlockRead())
  async function obsolete(action) {
    const n = s.frames
    await start()
    const result = await action()
    await release()
    const state = await finish()
    return (
      result &&
      state.ok &&
      state.release &&
      state.requests === 1 &&
      state.pending >= 1 &&
      state.checks === 0 &&
      s.frames === n &&
      !(await error.count()) &&
      (await safe())
    )
  }
  async function deliver(before = async () => true) {
    const endpoint = await start()
    const prior = await before()
    await control.evaluate((el) => el.click())
    const single = await input(
      ctx,
      s,
      ['codex', 'resume', '--remote', 'unix://' + endpoint, ctx.thread].join(' ') + '\r',
      release,
    )
    const state = await finish()
    await until(() => confirmed(ctx))
    return (
      prior &&
      single &&
      state.ok &&
      state.requests === 1 &&
      state.pending >= 1 &&
      state.checks === 1 &&
      (await safe())
    )
  }
  check(
    'W23-192',
    s.scope &&
      (await control.isEnabled()) &&
      (await control.textContent()).trim() === (narrow ? '恢复' : '恢复会话') &&
      (await control.getAttribute('title')).includes('空闲命令行'),
    '就绪窗口与已选会话匹配，标题提供恢复入口和使用条件，未主动执行',
  )
  if (narrow) await tap('系统键盘')
  else await desktop.focus()
  await control.evaluate((el) =>
    el.addEventListener('pointerdown', (e) => (window.fixtureState.prevented = e.defaultPrevented), {
      once: true,
    }),
  )
  await start(true)
  check(
    'W23-202',
    (await page.evaluate(() => window.fixtureState.prevented)) &&
      (await focused(narrow ? keyboard : desktop)) &&
      !s.frames &&
      (await noClip()),
    '恢复按钮按下保持终端原输入焦点，等待时不读取剪贴板或写入终端',
  )
  await release()
  const lost = await finish()
  await error.waitFor()
  check(
    'W23-197',
    lost.ok && lost.requests === 1 && !lost.pending && !lost.checks && !s.frames && (await safe()),
    '浏览器仅在首次成功 H079 回包中去掉绑定来模拟端点缺失，提示核对连接，不继续读待办或输入。未声称服务端实际拒绝',
  )
  await start()
  const typed = await input(ctx, s, 'k', () => (narrow ? keyboard.fill('k') : page.keyboard.press('k')))
  await release()
  const stale = await finish()
  await until(() => confirmed(ctx))
  check(
    'W23-198',
    typed &&
      stale.ok &&
      stale.pending >= 1 &&
      !stale.checks &&
      s.frames === 1 &&
      s.bytes === 1 &&
      !(await error.count()),
    '端点返回前独立键入，原请求继续核验待办代次，晚到的旧结果未写命令或回车',
  )
  if (!narrow) {
    const first = await deliver()
    check(
      'W23-193',
      first && (await focused(desktop)) && (await noClip()) && s.frames === 2,
      '明确点击后按顺序读取真实端点、待办代次和敏感身份。模拟收端只计一次匹配的独立输入，不启动进程',
    )
    check(
      'W23-195',
      first && s.frames === 2,
      'Linux 端点为本夹具返回的固定绝对 Socket，目标与原会话号匹配，不覆盖包含歧义引号的路径',
    )
    const moved = await deliver(async () => {
      await chat.focus()
      return focused(chat)
    })
    check(
      'W23-357',
      moved && s.frames === 3 && (await focused(desktop)) && (await noClip()),
      '只移焦到聊天输入框，复核后原通道收到一次匹配输入，桌面焦点回到终端。没有发聊天消息',
    )
    return
  }
  const candidate = await obsolete(async () => {
    await keyboard.evaluate((el) => {
      el.dispatchEvent(new CompositionEvent('compositionstart', { bubbles: true }))
      el.value = '候'
    })
    return focused(keyboard)
  })
  check(
    'W23-199',
    candidate && (await keyboard.evaluate((el) => el.value.length === 1)),
    '等待期间开始合成，真实端点与待办返回后保留候选，不发起敏感复核或终端输入',
  )
  await keyboard.blur()
  await tap('命令键盘')
  for (const [id, name] of [
    ['W23-660', 'Ctrl'],
    ['W23-661', 'Alt'],
  ]) {
    if (name === 'Alt') await tap('更多按键')
    const retired = await obsolete(async () => {
      await tap(name)
      return selected(name)
    })
    check(
      id,
      retired && (await selected(name)),
      name + ' 预选使旧恢复失效。复核待办后未补发，修饰和恢复按钮仍可用',
    )
    await tap(name)
  }
  const changed = await obsolete(async () => {
    await tap('系统键盘')
    return focused(keyboard)
  })
  check(
    'W23-662',
    changed && (await active('system')),
    '命令页切到系统键盘后，旧恢复在待办复核后停止，无旧错误',
  )
  const opened = await obsolete(async () => {
    await manage(ctx, true)
    return panel.locator('.terminal-options').isVisible()
  })
  check(
    'W23-663',
    opened && (await active('read')),
    '等待期间明确打开管理区，旧恢复在待办复核后停止，通道仍可用',
  )
  const closed = await obsolete(async () => {
    await manage(ctx, false)
    return !(await panel.locator('.terminal-options').count())
  })
  check(
    'W23-671',
    closed && (await active('read')),
    '使用槽位按钮关闭原本已展开的管理区，待办复核后恢复作废，终端仍打开',
  )
  const system = async () => {
    await tap('系统键盘')
    await until(() => focused(keyboard))
  }
  await system()
  const first = await deliver()
  const afterSystem = first && (await active('read')) && !(await focused(keyboard)) && (await noClip())
  await tap('命令键盘')
  await tap('大写')
  await tap('Ctrl')
  const second = await deliver()
  check(
    'W23-194',
    afterSystem &&
      second &&
      (await active('command')) &&
      (await selected('大写')) &&
      !(await selected('Ctrl')) &&
      (await noClip()) &&
      s.frames === 3,
    '各自明确点击后，真实端点、待办和设备核验成功才允许模拟输入。系统框失焦回到阅读，命令键盘保留大写但清除 Ctrl。无真实终端',
  )
  await page.evaluate(() => {
    navigator.clipboard.readText = async () => {
      window.fixtureState.reads++
      return new Promise((resolve) => {
        window.givePaste = () => {
          delete window.givePaste
          resolve('☆')
        }
      })
    }
  })
  const replaced = await obsolete(async () => {
    await tap('粘贴')
    return page.evaluate(() => !!window.givePaste)
  })
  check(
    'W23-664',
    replaced && (await page.evaluate(() => window.fixtureState.reads === 1)),
    '发起未完成的标题粘贴使原恢复过期，待办复核后没有终端输入',
  )
  await manage(ctx, true)
  await page.evaluate(() => window.givePaste())
  await tap('粘贴')
  await page.waitForFunction(() => !!window.givePaste)
  const remained = await deliver(async () => {
    await page.evaluate(() => window.givePaste())
    const before = s.frames === 3 && (await safe())
    await activate(panel.locator('.screen'))
    return before && !(await panel.locator('.terminal-options').count())
  })
  check(
    'W23-654',
    remained && s.frames === 4 && (await page.evaluate(() => window.fixtureState.reads === 2)),
    '先点击恢复，再返回未完成的旧粘贴。未采用旧文本，只有更晚的恢复能通过全部核验',
  )
  check(
    'W23-672',
    remained && (await active('read')) && s.frames === 4,
    '触摸终端显示区收起管理操作时没有变更输入，恢复仍按原会话核验并且只输入一次',
  )
}
await probe(run)
