import assert from 'node:assert/strict'
import { engine } from '../../frontend/tests/fixture-browser.mjs'
import { button, check, narrow } from './registry_fixture.mjs'
import { attach, confirmed, exact, input, manage, probe, until } from './terminal_probe.mjs'

const focused = (el) => el.evaluate((e) => e === document.activeElement)
async function direct(field, value) {
  await field.evaluate((el, text) => {
    const e = new Event('paste', { bubbles: true, cancelable: true })
    Object.defineProperty(e, 'clipboardData', { value: { getData: (k) => (k === 'text/plain' ? text : '') } })
    el.dispatchEvent(e)
    if (!e.defaultPrevented) throw Error('Fixture paste escaped')
  }, value)
}
async function guard(ctx, s, field) {
  const { panel, page, activate } = ctx
  if (narrow) await activate(button(panel, '系统键盘'))
  else await field.focus()
  const key = narrow ? 'Tab' : '回车'
  for (const [id, k, type] of [
    [330, '恢复会话', 'mousedown'],
    [331, '粘贴', 'mousedown'],
    [narrow ? 333 : 332, key, 'mousedown'],
    [narrow ? 205 : 204, key, 'pointerdown'],
  ]) {
    const ok = await button(panel, k).evaluate((el, name) => {
      const e = new (name === 'pointerdown' ? PointerEvent : MouseEvent)(name, {
        bubbles: true,
        cancelable: true,
      })
      el.dispatchEvent(e)
      return e.defaultPrevented
    }, type)
    check(
      'W23-' + id,
      ok && (await focused(field)) && !s.frames && (await page.evaluate(() => !window.fixtureState.reads)),
      '单独合成 ' + k + ' ' + type + ' 阻止默认焦点变化，未读取也未发输入',
    )
  }
}
async function review(ctx, s, field) {
  const { panel, page, activate } = ctx
  const tap = (k) => activate(button(panel, k))
  const dialog = panel.getByRole('dialog', { name: '确认粘贴', exact: true })
  const skip = dialog.getByRole('checkbox')
  const mask = panel.locator('.paste-backdrop')
  const risk = 'k\nk'
  const current = async () => await dialog.locator('pre').evaluate((el, v) => el.textContent === v, risk)
  const n = s.frames
  let changed = false
  page.on('request', (req) => {
    if (req.method() !== 'GET' && /appearance|settings/.test(req.url())) changed = true
  })
  async function start() {
    if (narrow && !(await focused(field))) await tap('系统键盘')
    await field.focus()
    await direct(field, risk)
    await dialog.waitFor()
    assert.ok(await current())
  }
  async function cancelled() {
    await dialog.waitFor({ state: 'detached' })
    await until(() => focused(narrow ? panel : field))
    return !changed && s.frames === n && (await confirmed(ctx))
  }
  const backdrop = () => mask.tap({ position: { x: 4, y: 4 } })
  await start()
  await activate(skip)
  await direct(panel.locator('.xterm-helper-textarea'), 'k')
  check(
    'W23-258',
    (await current()) && (await skip.isChecked()) && s.frames === n && !changed,
    '勾选后再次合成系统粘贴，原确认内容与勾选均保留，没有输入',
  )
  await activate(skip)
  check(
    'W23-259',
    !(await skip.isChecked()) && (await current()) && !changed && s.frames === n,
    '撤销当次勾选不保存账号偏好或写入终端',
  )
  await activate(skip)
  await tap('取消')
  assert.ok(await cancelled())
  await start()
  check(
    'W23-260',
    !(await skip.isChecked()) && !changed && s.frames === n,
    '上次勾选后取消，下次需确认的系统粘贴恢复未勾选',
  )
  await tap('取消')
  assert.ok(await cancelled())
  if (narrow) {
    for (const id of [350, 351]) {
      await start()
      await activate(skip)
      if (id === 350) await backdrop()
      else await tap('取消')
      const closed =
        (await cancelled()) &&
        (await panel.locator('.terminal-keyboard.read').isVisible()) &&
        !(await focused(field))
      await start()
      check(
        'W23-' + id,
        closed && !(await skip.isChecked()),
        '手机从系统输入进入确认，勾选后点' +
          (id === 350 ? '遮罩' : '取消') +
          '。面板恢复阅读焦点，下次仍未勾选',
      )
      await tap('取消')
      assert.ok(await cancelled())
    }
    await tap('命令键盘')
    for (const id of [675, 676]) {
      await tap('Ctrl')
      await tap('大写')
      await tap('V')
      await page.waitForFunction(() => !!window.pendingReads.length)
      await page.evaluate((v) => window.releaseRead(v), risk)
      await dialog.waitFor()
      assert.ok(await current())
      if (id === 675) await backdrop()
      else await tap('取消')
      check(
        'W23-' + id,
        (await cancelled()) &&
          (await panel.locator('.terminal-keyboard.command').isVisible()) &&
          (await button(panel, 'Ctrl').getAttribute('aria-pressed')) === 'false' &&
          (await button(panel, '大写').getAttribute('aria-pressed')) === 'false' &&
          !(await focused(field)),
        '命令键盘 Ctrl+大写 V 多行确认后点' +
          (id === 675 ? '遮罩' : '取消') +
          '，保持命令布局并聚焦面板，修饰与大写复位，不输入',
      )
    }
  } else if (engine === 'chromium') {
    const center = async (el) => {
      const b = await el.boundingBox()
      return [b.x + b.width / 2, b.y + b.height / 2]
    }
    for (const id of [352, 353]) {
      await start()
      const b = await mask.boundingBox()
      const outside = [b.x + 4, b.y + 4]
      const from = id === 352 ? await center(dialog.locator('strong')) : outside
      const to = id === 352 ? outside : await center(button(panel, '原样发送'))
      await page.mouse.move(...from)
      await page.mouse.down()
      await page.mouse.move(...to, { steps: 8 })
      await page.mouse.up()
      check(
        'W23-' + id,
        await cancelled(),
        '仅 Chromium，' +
          (id === 352 ? '从预览标题拖到遮罩' : '从遮罩拖到发送按钮') +
          '松开，按遮罩取消，未写入或保存偏好',
      )
    }
  }
}
async function run(ctx) {
  if (!ctx.enabled) return
  const { panel, page, activate } = ctx
  const s = await attach(ctx)
  const field = panel.locator(narrow ? '.native-input' : '.xterm-helper-textarea')
  const tap = (k) => activate(button(panel, k))
  const pressed = async (k) => (await button(panel, k).getAttribute('aria-pressed')) === 'true'
  await page.evaluate(() => {
    const q = (window.pendingReads = [])
    navigator.clipboard.readText = () =>
      new Promise((resolve, reject) => {
        window.fixtureState.reads++
        q.push({ resolve, reject })
      })
    window.releaseRead = (text, newest = false) => {
      const op = newest ? q.pop() : q.shift()
      if (text === null) op.reject(new Error('Denied by fixture'))
      else op.resolve(text)
    }
  })
  const begin = async (viaKeys = false) => {
    const length = await page.evaluate(() => window.pendingReads.length)
    if (viaKeys) {
      await tap('Ctrl')
      await tap('v')
    } else await tap('粘贴')
    await page.waitForFunction((n) => window.pendingReads.length === n + 1, length)
  }
  const release = (v = 'z', newest = false) =>
    page.evaluate((args) => window.releaseRead(...args), [v, newest])
  const clean = async () => {
    await page.waitForTimeout(80)
    return !ctx.invalid && (await confirmed(ctx)) && !(await panel.locator('.paste').count())
  }
  async function send(v, fn) {
    const ok = await input(ctx, s, v, fn)
    await until(() => confirmed(ctx))
    return ok
  }
  await guard(ctx, s, field)
  await begin()
  await begin()
  const latest = await send(['k', '\r'], () => release('k', true))
  await release()
  check(
    'W23-254',
    latest && (await clean()) && s.frames === 2,
    '两次标题粘贴，后一次先完成。只有最后一次的单字与独立回车到达，第一次迟到结果作废',
  )
  if (narrow) await tap('系统键盘')
  await begin()
  const pasted = await send('b', () => direct(field, 'b'))
  await release()
  check(
    'W23-255',
    pasted && (await clean()) && s.frames === 3,
    '系统直接粘贴打断等待读取，只有新文本，没有额外回车',
  )
  await begin()
  const typed = await send('k', () => (narrow ? field.fill('k') : page.keyboard.press('k')))
  await release()
  check(
    narrow ? 'W23-655' : 'W23-656',
    typed && (await clean()) && s.frames === 4,
    '标题粘贴等待期间在' + (narrow ? '系统输入框' : '桌面 xterm') + '提交字符，只有该字符到达',
  )
  if (!narrow) {
    await begin()
    await page.keyboard.press('Control+Shift+C')
    await panel.locator('.copy-output').waitFor()
    await tap('返回终端')
    await release()
    check(
      'W23-256',
      (await clean()) && s.frames === 4 && (await focused(field)),
      '无选区时进入并退出只读快照，模拟旧剪贴板此后才完成，未补发',
    )
  } else {
    await begin()
    await tap('命令键盘')
    await release()
    check(
      'W23-649',
      (await clean()) && (await panel.locator('.terminal-keyboard.command').isVisible()) && s.frames === 4,
      '等待读取时由系统模式切换命令模式，旧粘贴失效',
    )
    await tap('更多按键')
    for (const [id, k] of [
      [650, 'Ctrl'],
      [651, 'Alt'],
      [657, 'Alt'],
    ]) {
      await begin(id === 657)
      await tap(k)
      await release()
      check(
        'W23-' + id,
        (await clean()) && (await pressed(k)) && s.frames === 4,
        (id === 657 ? 'Ctrl+v' : '标题粘贴') + ' 等待读取期间选择 ' + k + '，新修饰保留，旧读取未发送',
      )
      await tap(k)
    }
    await tap('更多按键')
    await begin(true)
    await tap('123')
    await tap('更多符号')
    await tap('更多按键')
    const valid = await send('j', () => release('j'))
    check(
      'W23-658',
      valid &&
        (await clean()) &&
        s.frames === 5 &&
        (await pressed('更多符号')) &&
        (await button(panel, '更多按键').getAttribute('aria-expanded')) === 'true',
      '命令键盘 Ctrl+v 读取期间只切换符号页、更多符号和额外行，普通文本仍只送一帧，不追加回车',
    )
    for (const [id, open] of [
      [652, true],
      [653, false],
    ]) {
      await begin()
      await manage(ctx, open)
      await release()
      check(
        'W23-' + id,
        (await clean()) &&
          s.frames === 5 &&
          (await button(panel, '终端 1 管理').getAttribute('aria-expanded')) === String(open),
        '等待读取期间' + (open ? '展开' : '收起') + '管理区，迟到结果未送入终端',
      )
    }
    for (const [id, k] of [
      [647, '系统键盘'],
      [648, '命令键盘'],
    ]) {
      await manage(ctx, true)
      await tap(k)
      check(
        'W23-' + id,
        (await button(panel, '终端 1 管理').getAttribute('aria-expanded')) === 'false' &&
          (await focused(field)) === (id === 647) &&
          (id === 647 || (await button(panel, 'k').isVisible())),
        '阅读模式打开管理区后点 ' + k + '，管理区收回，焦点符合新模式',
      )
    }
    await begin()
    await tap('系统键盘')
    await release(null)
    await exact(panel, '剪贴板不可用，请使用系统复制或粘贴。').waitFor()
    check(
      'W23-659',
      (await focused(field)) && s.frames === 5 && (await clean()),
      '切换键盘后旧读取被浏览器模拟拒绝，显示不可用提示且新输入焦点保留，没有终端内容',
    )
  }
  await review(ctx, s, field)
  assert.ok(
    s.frames === (narrow ? 5 : 4) &&
      s.frames === s.bytes &&
      (await page.evaluate(() => !window.pendingReads.length)),
  )
}
await probe(run)
