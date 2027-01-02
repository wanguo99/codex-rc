import assert from 'node:assert/strict'
import { button, check, narrow } from './registry_fixture.mjs'
import { attach, confirmed, input, probe, until } from './terminal_probe.mjs'

async function run(ctx) {
  if (!ctx.enabled) return
  assert.ok(narrow, 'Use --simulation --narrow')
  const { page, panel, activate } = ctx
  const stream = await attach(ctx)
  const field = panel.locator('.native-input')
  const key = (k) => button(panel, k)
  const tap = (k) => activate(key(k))
  const pressed = async (k) => (await key(k).getAttribute('aria-pressed')) === 'true'
  const active = () => field.evaluate((el) => el === document.activeElement && !el.value)
  const system = async () => {
    if (!(await active())) await tap('系统键盘')
    await until(active)
  }
  async function sent(value, action) {
    const ok = await input(ctx, stream, value, action)
    await until(() => confirmed(ctx))
    return ok && !stream.closed && ctx.streams.length === 1
  }
  async function event(init) {
    return field.evaluate((el, values) => {
      let reached = false
      const listener = () => {
        reached = true
      }
      el.addEventListener('keydown', listener)
      const ev = new KeyboardEvent('keydown', { bubbles: true, cancelable: true, ...values })
      el.dispatchEvent(ev)
      el.removeEventListener('keydown', listener)
      return { reached, prevented: ev.defaultPrevented }
    }, init)
  }
  async function raw(code, k, extra = {}) {
    let edge
    const ok = await sent(Buffer.from([code]), async () => {
      edge = await event({ ctrlKey: true, key: k, ...extra })
    })
    return ok && edge.reached && edge.prevented && (await after(code))
  }
  async function after(code) {
    if (code === 13) {
      const read = (await panel.locator('.terminal-keyboard.read').isVisible()) && !(await active())
      await system()
      return read
    }
    return !(await pressed('Ctrl')) && (await active())
  }
  await system()
  check(
    'W23-176',
    await raw(4, 'd'),
    '合成 Ctrl 字母事件，浏览器默认处理被阻止。原通道收到单个匹配控制码，输入框保留焦点',
  )
  const letters = 'ABCDEFGHIJKLMNOPQRSTUWXYZ'
  for (const [i, letter] of [...letters].entries()) {
    const code = letter.charCodeAt(0) - 64
    const cap = await raw(code, letter)
    const lower = await raw(code, letter.toLowerCase())
    check(
      'W23-' + (261 + i),
      cap && lower,
      '系统键盘合成 Ctrl+' +
        letter +
        '，大小写分别触发且各只送单个预期控制字节。' +
        (code === 13 ? '回车后返回阅读模式' : '系统框继续持有焦点'),
    )
  }
  for (const [id, init, label] of [
    [286, { ctrlKey: true, metaKey: true, key: 'k' }, '带 Meta 的 Ctrl 字母'],
    [287, { ctrlKey: true, key: '[' }, 'Ctrl 标点'],
    [288, { ctrlKey: true, key: 'c', isComposing: true }, '合成中 Ctrl 字母'],
    [289, { ctrlKey: true, shiftKey: true, key: 'V' }, 'Ctrl+Shift+V'],
    [290, { metaKey: true, shiftKey: true, key: 'V' }, 'Meta+Shift+V'],
  ]) {
    const n = stream.frames,
      evt = await event(init)
    check(
      'W23-' + id,
      !evt.prevented &&
        evt.reached === id < 289 &&
        (await active()) &&
        stream.frames === n &&
        (await confirmed(ctx)),
      '合成 ' +
        label +
        ' 保留浏览器默认处理，不写入终端。' +
        (id > 288 ? '捕获阶段截断传播' : '保留字段事件'),
    )
  }
  check(
    'W23-291',
    (await raw(22, 'v', { altKey: true })) && (await page.evaluate(() => window.fixtureState.reads === 0)),
    '合成 Ctrl+Alt+V 跳过系统粘贴截获，单独发送 0x16，未读剪贴板',
  )
  async function assisted(k, code) {
    await tap('Ctrl')
    if (!(await pressed('Ctrl')) || !(await active())) return false
    const ok = await sent(Buffer.from([code]), () => field.fill(k))
    return ok && (await after(code))
  }
  const grouped = [...letters, ...String.fromCharCode(64, 91, 92, 93, 94, 95)]
  for (const [i, k] of grouped.entries()) {
    const code = i < letters.length ? k.charCodeAt(0) - 64 : [0, 27, 28, 29, 30, 31][i - letters.length]
    const one = await assisted(k, code)
    const other = i < letters.length ? await assisted(k.toLowerCase(), code) : true
    check(
      'W23-' + (292 + i),
      one && other,
      '系统键盘预选 Ctrl 后输入' +
        (i < letters.length ? '字母 ' + k + ' 的两种大小写' : '标点编号 ' + (i - letters.length + 1)) +
        '，每次分别核对单字节、输入清空与修饰复位。' +
        (code === 13 ? '回车后返回阅读模式' : '原生焦点保留'),
    )
  }
  await page.evaluate(() => {
    navigator.clipboard.readText = async () => {
      window.fixtureState.reads++
      return '☆'
    }
  })
  for (const [k, id] of [
    ['v', 'W23-217'],
    ['V', 'W23-323'],
  ]) {
    await tap('Ctrl')
    const activeCtrl = await pressed('Ctrl')
    const once = await sent('☆', () => field.fill(k))
    check(
      id,
      once &&
        activeCtrl &&
        !(await pressed('Ctrl')) &&
        (await active()) &&
        (await page.evaluate((n) => window.fixtureState.reads === n, k === 'v' ? 1 : 2)),
      '辅助 Ctrl 加' +
        (k === 'v' ? '小写' : '大写') +
        ' V 使用模拟系统剪贴板。只送纯文本，未送控制码或自动回车',
    )
  }
  await tap('Ctrl')
  const plain = await sent('ab', () => field.fill('ab'))
  check(
    'W23-324',
    plain && !(await pressed('Ctrl')) && (await active()),
    'Ctrl 加多字符输入原样编码，未逐字转换且修饰复位',
  )
  await tap('更多按键')
  const n = stream.frames
  await tap('Ctrl')
  check(
    'W23-185',
    (await pressed('Ctrl')) && (await active()) && stream.frames === n,
    '系统辅助 Ctrl 激活，仅更新待用修饰',
  )
  await tap('Ctrl')
  check(
    'W23-187',
    !(await pressed('Ctrl')) && stream.frames === n,
    '再次点击已激活的系统辅助 Ctrl 后复位，没有输入',
  )
  await tap('Alt')
  check(
    'W23-186',
    (await pressed('Alt')) && (await active()) && stream.frames === n,
    '系统辅助 Alt 激活，仅更新待用修饰',
  )
  await tap('Alt')
  check(
    'W23-188',
    !(await pressed('Alt')) && stream.frames === n,
    '再次点击已激活的系统辅助 Alt 后复位，没有输入',
  )
  await tap('Ctrl')
  await tap('Alt')
  const alt = (await pressed('Alt')) && !(await pressed('Ctrl')) && stream.frames === n
  check(
    'W23-325',
    alt && (await sent('\x1bk', () => field.fill('k'))) && !(await pressed('Alt')),
    'Ctrl 后选择 Alt，下一次输入只加 Esc 前缀，修饰复位',
  )
  await tap('Alt')
  await tap('Ctrl')
  const ctrl = (await pressed('Ctrl')) && !(await pressed('Alt')) && stream.frames === n + 1
  check(
    'W23-326',
    ctrl && (await sent('\x0b', () => field.fill('k'))) && !(await pressed('Ctrl')),
    'Alt 后选择 Ctrl，下一次单字母只转控制码，修饰复位',
  )
  await tap('Alt')
  check(
    'W23-327',
    (await pressed('Alt')) &&
      (await sent('\x03', () => tap('Ctrl+C'))) &&
      !(await pressed('Alt')) &&
      (await active()),
    'Alt 后使用专用中断键，只送一次 0x03，清除修饰并保留输入焦点',
  )
  await tap('Alt')
  await field.evaluate((el) => {
    el.value = 'k'
  })
  check(
    'W23-328',
    (await pressed('Alt')) &&
      (await sent(['k', '\r'], () => tap('回车'))) &&
      (await panel.locator('.terminal-keyboard.read').isVisible()) &&
      !(await active()),
    '先清除 Alt，再依次提交暂存和回车，不加 Esc，原生字段失焦并回到阅读',
  )
  assert.ok(stream.frames === 116 && stream.bytes === 122)
}
await probe(run)
