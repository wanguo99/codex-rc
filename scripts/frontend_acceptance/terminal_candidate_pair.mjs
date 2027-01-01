import assert from 'node:assert/strict'
import { button, check, narrow } from './registry_fixture.mjs'
import { attach, confirmed, input, probe, until } from './terminal_probe.mjs'

const focused = (el) => el.evaluate((node) => node === document.activeElement)
const pressed = (el, attr = 'aria-pressed') => el.getAttribute(attr).then((x) => x === 'true')
const palette = (el) =>
  el.evaluate((node) => [getComputedStyle(node).color, getComputedStyle(node).backgroundColor])
async function layout(ctx, s) {
  const { panel, activate } = ctx
  const key = (name) => button(panel, name)
  check(
    'W23-639',
    (await focused(panel)) &&
      (await panel.getAttribute('tabindex')) === '-1' &&
      !(await focused(panel.locator('.native-input'))),
    '就绪后紧凑面板取得焦点，未主动激活手机输入框',
  )
  const resume = key('恢复会话'),
    manage = key('终端 1 管理')
  check(
    'W23-397',
    (await manage.isVisible()) &&
      !(await pressed(manage, 'aria-expanded')) &&
      /终端 1.*▾/.test(await manage.textContent()) &&
      (await resume.textContent()).trim() === '恢复' &&
      (await panel
        .locator('header button')
        .evaluateAll(
          (nodes) => nodes.length >= 4 && nodes.every((node) => node.getBoundingClientRect().height >= 40),
        )),
    '槽位与展开箭头可读。恢复按钮保留完整无障碍名称，紧凑标题动作均达到 40 像素',
  )
  await activate(key('命令键盘'))
  for (const [id, label, before, after] of [
    ['W23-644', '大写', 'q', 'Q'],
    ['W23-645', '更多符号', '1', '['],
  ]) {
    if (label === '更多符号') await activate(key('123'))
    const k = key(label)
    await until(() => k.evaluate((el) => !el.matches(':active')))
    const prior = await palette(k)
    const off = !(await pressed(k)) && (await key(before).isVisible())
    await activate(k)
    await until(async () => (await pressed(k)) && (await k.evaluate((el) => !el.matches(':active'))))
    const on = await palette(k)
    check(
      id,
      off &&
        (await pressed(k)) &&
        (await key(after).isVisible()) &&
        prior[0] !== on[0] &&
        prior[1] === on[1] &&
        on[0] === 'rgb(16, 23, 33)' &&
        on[1] === 'rgb(34, 49, 70)' &&
        !s.frames,
      label + '切换实际字符布局，按下态仍保留特殊键深色背景，字色转为深色。只核对此浏览器的计算样式',
    )
  }
  const more = key('更多按键')
  const green = async (k, attr) =>
    (await pressed(k, attr)) && (await palette(k)).join('|') === 'rgb(16, 23, 33)|rgb(141, 228, 194)'
  await activate(more)
  await activate(key('Ctrl'))
  const ctrl = await green(key('Ctrl'))
  await activate(key('Alt'))
  check(
    'W23-643',
    ctrl &&
      (await green(key('Alt'))) &&
      (await green(more, 'aria-expanded')) &&
      !(await pressed(key('Ctrl'))) &&
      !s.frames,
    'Ctrl、Alt 与展开键按下时的无障碍状态和计算颜色一致，互斥修饰不写字节',
  )
  const old = await panel.locator('.terminal-keyboard.command').elementHandle()
  await activate(key('系统键盘'))
  await activate(key('命令键盘'))
  check(
    'W23-640',
    (await old.evaluate((el) => !el.isConnected)) &&
      (await key('q').isVisible()) &&
      !(await pressed(key('大写'))) &&
      !(await pressed(more, 'aria-expanded')) &&
      !(await key('Alt').count()) &&
      !(await key('[').count()) &&
      ctx.streams.length === 1 &&
      !s.frames,
    '切至系统再返回命令键盘后恢复小写字母页和默认附加行，保留同一通道',
  )
  await old.dispose()
  const retired = await key('q').elementHandle()
  await activate(key('收起终端'))
  await panel.waitFor({ state: 'hidden' })
  await retired.evaluate((el) => el.click())
  await activate(ctx.header)
  await panel.locator('.terminal-keyboard.read').waitFor()
  const detached = await retired.evaluate((el) => {
    el.click()
    return !el.isConnected
  })
  await retired.dispose()
  check(
    'W23-638',
    detached &&
      (await focused(panel)) &&
      !s.frames &&
      !s.closed &&
      ctx.streams.length === 1 &&
      (await confirmed(ctx)),
    '收起和重开期间分别触发旧按键。重建后的阅读键盘沿用原通道，没有接收已卸载元素的输入',
  )
}

async function stale(ctx, s, field) {
  const { panel, activate } = ctx
  const clean = async () => !s.frames && !(await panel.locator('.paste').count()) && (await confirmed(ctx))
  const inputIgnored = await field.evaluate((el) => {
    el.value = '候'
    el.dispatchEvent(new InputEvent('input', { bubbles: true, data: el.value }))
    return el !== document.activeElement && el.value.length === 1
  })
  const edits = await field.evaluate((el) =>
    ['deleteContentBackward', 'insertLineBreak', 'insertFromDrop', 'insertFromPaste'].every((inputType) =>
      el.dispatchEvent(
        new InputEvent('beforeinput', { bubbles: true, cancelable: true, inputType, data: '候' }),
      ),
    ),
  )
  check(
    'W23-632',
    edits && (await clean()),
    '阅读模式收到旧原生删除、换行、拖放和粘贴预编辑，未阻止默认动作或写入终端',
  )
  const key = await field.evaluate((el) =>
    el.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true })),
  )
  check('W23-633', key && (await clean()), '未激活的原生字段收到迟到回车，未映射控制字节')
  check('W23-634', (await paste(field)) && (await clean()), '迟到的原生粘贴被截断，未创建预览或发送内容')
  await field.evaluate((el) => {
    for (const t of ['compositionstart', 'compositionend'])
      el.dispatchEvent(new CompositionEvent(t, { bubbles: true, data: el.value }))
  })
  await activate(button(panel, '系统键盘'))
  const active = (await focused(field)) && (await field.evaluate((el) => !el.value))
  check(
    'W23-631',
    inputIgnored && active && (await clean()),
    '阅读时旧输入原本留在 DOM，切回系统键盘清空旧值，没有补发',
  )
  check(
    'W23-635',
    active && (await clean()) && (await panel.locator('.terminal-keyboard.system').isVisible()),
    '未激活字段收到迟到合成开始和结束，不占用后续输入。重新激活后候选为空',
  )
}
async function paste(field) {
  return field.evaluate((el) => {
    const data = new DataTransfer()
    data.setData('text/plain', '合\n成')
    const ev = new ClipboardEvent('paste', { bubbles: true, cancelable: true, clipboardData: data })
    // Firefox can discard constructor-supplied data in untrusted paste events.
    if (ev.clipboardData?.getData('text/plain') !== '合\n成')
      Object.defineProperty(ev, 'clipboardData', { value: data })
    if (ev.clipboardData.getData('text/plain') !== '合\n成') throw Error('Fixture paste data missing')
    let reached = false
    const listener = () => {
      reached = true
    }
    el.addEventListener('paste', listener)
    el.dispatchEvent(ev)
    el.removeEventListener('paste', listener)
    return ev.defaultPrevented && !reached
  })
}
async function begin(field) {
  await field.evaluate((el) => {
    el.dispatchEvent(new CompositionEvent('compositionstart', { bubbles: true }))
    el.value = '候'
    el.dispatchEvent(new InputEvent('input', { bubbles: true, isComposing: true, data: el.value }))
  })
}
async function composition(ctx, s, field) {
  const { panel, activate, page } = ctx
  const key = (name) => button(panel, name)
  const clean = async () =>
    !s.frames &&
    (await focused(field)) &&
    (await field.evaluate((el) => el.value === '候')) &&
    !(await panel.locator('.paste').count()) &&
    (await confirmed(ctx))
  let reads = 0
  page.on('request', (r) => {
    if (/\/(status|auth\/session|pending)$/.test(new URL(r.url()).pathname)) reads++
  })
  await begin(field)
  await activate(key('粘贴'))
  const noRead = (await clean()) && (await page.evaluate(() => !window.fixtureState.reads))
  await activate(key('恢复会话'))
  const noResume = (await clean()) && !reads && (await key('恢复会话').isEnabled())
  await activate(key('终端 1 管理'))
  const hidden = (await clean()) && !(await pressed(key('终端 1 管理'), 'aria-expanded'))
  for (const k of ['Ctrl', '↑', '回车']) await activate(key(k))
  const noKey = (await clean()) && !(await pressed(key('Ctrl')))
  for (const k of ['命令键盘', '收起键盘']) await activate(key(k))
  const stable = (await clean()) && (await panel.locator('.terminal-keyboard.system').isVisible())
  const denied = (await paste(field)) && (await clean())
  const committed = await input(ctx, s, '候', () =>
    field.evaluate((el) =>
      el.dispatchEvent(new CompositionEvent('compositionend', { bubbles: true, data: el.value })),
    ),
  )
  await until(() => confirmed(ctx))
  const one = committed && s.frames === 1 && s.bytes === 3 && (await field.evaluate((el) => el.value === ''))
  check(
    'W23-665',
    noRead && one && (await page.evaluate(() => !window.fixtureState.reads)),
    '合成中点击标题粘贴不读取剪贴板，提交后也未补读',
  )
  check('W23-666', noResume && one && !reads, '合成中点击恢复没有请求状态端点或身份核对，提交后不补发')
  check(
    'W23-667',
    hidden && one && !(await pressed(key('终端 1 管理'), 'aria-expanded')),
    '候选未提交时无法展开管理，提交后仍收起',
  )
  check('W23-668', noKey && one, '候选期间 Ctrl、上箭头与回车均未执行，只提交最终选词一次')
  check(
    'W23-669',
    stable && one && (await focused(field)),
    '切换命令键盘和收起均被拦截，候选和原输入焦点保留',
  )
  check(
    'W23-670',
    denied && one && !(await panel.locator('.paste').count()),
    '原生 paste 被捕获且不传播，不弹出预览或补发旧粘贴',
  )
}
async function pending(ctx, s, field) {
  await begin(field)
  let blocked = false
  const once = await input(ctx, s, '候', async () => {
    blocked = await field.evaluate((el) => {
      el.dispatchEvent(new CompositionEvent('compositionend', { bubbles: true, data: el.value }))
      const key = new KeyboardEvent('keydown', { bubbles: true, cancelable: true, key: 'Enter' })
      el.dispatchEvent(key)
      return (
        key.defaultPrevented &&
        ['deleteContentBackward', 'insertLineBreak'].every(
          (inputType) =>
            !el.dispatchEvent(new InputEvent('beforeinput', { bubbles: true, cancelable: true, inputType })),
        )
      )
    })
  })
  await until(() => confirmed(ctx))
  check(
    'W23-636',
    once && blocked && s.frames === 2 && s.bytes === 6 && (await focused(field)),
    '合成结束同一事件循环内的 Enter、删除及换行均被阻止，待提交候选只写一次',
  )
  await begin(field)
  let prevented = false
  const ordered = await input(ctx, s, ['\x03', '候'], async () => {
    prevented = await field.evaluate((el) => {
      el.dispatchEvent(new CompositionEvent('compositionend', { bubbles: true, data: el.value }))
      return !el.dispatchEvent(
        new KeyboardEvent('keydown', { bubbles: true, cancelable: true, key: 'c', ctrlKey: true }),
      )
    })
  })
  await until(() => confirmed(ctx))
  check(
    'W23-637',
    ordered && prevented && s.frames === 4 && s.bytes === 10 && (await field.evaluate((el) => !el.value)),
    '仅合成键盘事件与内存接收端。等待候选定时器时外接 Ctrl+C 先送 0x03，随后候选单独提交',
  )
}
await probe(async (ctx) => {
  if (!ctx.enabled) return
  assert.ok(narrow, 'Use --simulation --narrow')
  const s = await attach(ctx)
  const field = ctx.panel.locator('.native-input')
  await layout(ctx, s)
  await stale(ctx, s, field)
  await composition(ctx, s, field)
  await pending(ctx, s, field)
})
