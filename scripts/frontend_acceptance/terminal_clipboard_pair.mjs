import { button, check, narrow } from './registry_fixture.mjs'
import { attach, confirmed, exact, input, probe, until } from './terminal_probe.mjs'

const focused = (el) => el.evaluate((node) => node === document.activeElement)
async function buttons(ctx, s) {
  const { panel, page, activate, header } = ctx
  const clip = button(panel, '粘贴')
  const state = () => page.evaluate(() => window.fixtureState)
  const clean = async () => !s.frames && !(await panel.locator('.paste').count()) && (await confirmed(ctx))
  await page.evaluate(() => {
    let mode = 'empty'
    window.changeMode = (value) => {
      mode = value
    }
    const state = window.fixtureState
    navigator.clipboard.readText = async () => {
      state.reads++
      state.focus = document.activeElement.matches('.xterm-helper-textarea,.native-input')
      if (mode === 'empty') return ''
      if (mode === 'refused') throw Error('Denied by fixture')
      if (mode === 'large') return 'x'.repeat(262145)
      if (mode === 'single') return '☆'
      return new Promise((resolve) => {
        window.releasePaste = () => {
          delete window.releasePaste
          resolve('☆')
        }
      })
    }
  })
  const change = (value) => page.evaluate((v) => window.changeMode(v), value)
  await activate(clip)
  await exact(panel, '剪贴板中没有文本。').waitFor()
  check(
    'W23-208',
    (await state()).reads === 1 && (await clean()),
    '模拟空剪贴板只反馈没有文本，不发送终端字节或打开预览',
  )
  await change('refused')
  await activate(clip)
  await exact(panel, '剪贴板不可用，请使用系统复制或粘贴。').waitFor()
  check(
    'W23-209',
    (await state()).reads === 2 && (await clean()),
    '模拟读取被拒，提示改用系统操作，保留连接且不输入',
  )
  await change('large')
  await activate(clip)
  await exact(panel, '粘贴内容过长，请分段粘贴。').waitFor()
  check(
    'W23-218',
    (await state()).reads === 3 && (await clean()),
    '模拟本地文本长度为 262145 个 UTF-16 单元，超限提示且没有分帧写入',
  )
  await change('late')
  for (const id of ['W23-211', 'W23-210']) {
    await activate(clip)
    await page.waitForFunction(() => !!window.releasePaste)
    if (id === 'W23-210') {
      await activate(button(panel, '收起终端'))
      await panel.waitFor({ state: 'hidden' })
    } else await page.getByLabel('会话消息输入', { exact: true }).focus()
    const escaped = await page.locator('.ssh-terminal').evaluate((el) => !el.contains(document.activeElement))
    await page.evaluate(() => window.releasePaste())
    if (id === 'W23-210') {
      await activate(header)
      await panel.waitFor()
    }
    check(
      id,
      escaped && (await clean()) && ctx.streams.length === 1 && !s.closed,
      id === 'W23-210'
        ? '收起期间返回的旧粘贴结果在重开后也未送达'
        : '读取期间焦点离开当前终端，晚到的粘贴结果未输入',
    )
  }
  if (narrow) await activate(button(panel, '系统键盘'))
  else await panel.locator('.xterm-helper-textarea').focus()
  const target = panel.locator(narrow ? '.native-input' : '.xterm-helper-textarea')
  await clip.evaluate((el) =>
    el.addEventListener('pointerdown', (e) => (window.fixtureState.prevented = e.defaultPrevented), {
      once: true,
    }),
  )
  await change('single')
  const once = await input(ctx, s, ['☆', '\r'], () => activate(clip))
  await until(() => confirmed(ctx))
  const metrics = await state()
  check(
    'W23-203',
    metrics.prevented && metrics.focus && once,
    '标题粘贴按钮阻止指针按下的焦点迁移，读取前原输入目标保留焦点',
  )
  check(
    narrow ? 'W23-201' : 'W23-200',
    metrics.focus && metrics.reads === 6 && once && !(await panel.locator('.paste').count()) && s.bytes === 4,
    '标题粘贴显式读取一次模拟文本，不弹系统确认，字节只到原通道',
  )
  check(
    'W23-207',
    once &&
      s.frames === 2 &&
      (!narrow || (!(await focused(target)) && (await panel.locator('.terminal-keyboard.read').isVisible()))),
    '按默认偏好，按钮输入的末尾无换行，回车为独立一帧。手机原生输入框失焦并回到阅读',
  )
}

async function shortcuts(field, s) {
  for (const [id, action] of [
    ['W23-212', { ctrlKey: true, key: 'v' }],
    ['W23-213', { metaKey: true, key: 'v' }],
    ['W23-214', { shiftKey: true, key: 'Insert' }],
    ['W23-215', { ctrlKey: true, code: 'KeyV', key: '非' }],
  ]) {
    const stopped = await field.evaluate((el, init) => {
      let arrived = false
      const listener = () => {
        arrived = true
      }
      el.addEventListener('keydown', listener)
      const normal = el.dispatchEvent(
        new KeyboardEvent('keydown', { bubbles: true, cancelable: true, ...init }),
      )
      el.removeEventListener('keydown', listener)
      return !arrived && normal
    }, action)
    check(
      id,
      stopped && s.frames === 2,
      '合成 ' +
        (action.code || (action.metaKey ? 'Meta+V' : action.shiftKey ? 'Shift+Insert' : 'Ctrl+V')) +
        ' 在面板捕获阶段停止传播，保留浏览器默认处理，无额外控制字节',
    )
  }
}
async function paste(field, value) {
  return field.evaluate((el, text) => {
    const data = new DataTransfer()
    data.setData('text/html', '<b>!</b>')
    data.setData('text/plain', text)
    const event = new ClipboardEvent('paste', { bubbles: true, cancelable: true, clipboardData: data })
    // Firefox can discard constructor-supplied data in untrusted paste events.
    if (event.clipboardData?.getData('text/plain') !== text)
      Object.defineProperty(event, 'clipboardData', { value: data })
    if (event.clipboardData.getData('text/plain') !== text) throw Error('Fixture paste data missing')
    let arrived = false
    const listener = () => {
      arrived = true
    }
    el.addEventListener('paste', listener)
    el.dispatchEvent(event)
    el.removeEventListener('paste', listener)
    return !arrived && event.defaultPrevented
  }, value)
}
async function preview(ctx, s) {
  const { panel, page, activate } = ctx
  const field = panel.locator('.xterm-helper-textarea')
  if (!narrow) await field.focus()
  await shortcuts(field, s)
  const dialog = panel.getByRole('dialog', { name: '确认粘贴', exact: true })
  const cancel = button(dialog, '取消')
  const skip = dialog.getByRole('checkbox')
  let changes = 0
  page.on('request', (req) => {
    if (req.method() !== 'GET' && /appearance|settings/.test(req.url())) changes++
  })
  for (const [id, close, v] of [
    ['W23-219', 'W23-224', '☆\n☆'],
    ['W23-220', 'W23-225', '☆\u2029☆'],
    ['W23-221', 'W23-226', '☆\x07☆'],
  ]) {
    const captured = await paste(field, v)
    await dialog.waitFor()
    const unchanged = await dialog.locator('pre').evaluate((node, text) => node.textContent === text, v)
    check(
      id,
      captured &&
        unchanged &&
        (await cancel.isVisible()) &&
        (await focused(cancel)) &&
        (await dialog.locator('.warning').isVisible()) &&
        (await panel.locator('.terminal-content').evaluate((node) => node.inert)) &&
        !(await skip.isChecked()) &&
        s.frames === 2 &&
        !changes,
      (id === 'W23-219' ? '多行' : id === 'W23-220' ? 'Unicode 段落分隔' : '控制字符') +
        '触发原文预览和警示，聚焦取消、背景不可操作，未预选跳过确认或输入',
    )
    if (id === 'W23-219') {
      await activate(skip)
      check(
        'W23-222',
        (await skip.isChecked()) && !changes && s.frames === 2,
        '仅勾选不再提示，尚未发送时无账号设置写入',
      )
    }
    if (close === 'W23-224') await activate(cancel)
    else if (close === 'W23-225') {
      const mask = panel.locator('.paste-backdrop')
      const position = { x: 4, y: 4 }
      if (narrow) await mask.tap({ position })
      else await mask.click({ position })
    } else await page.keyboard.press('Escape')
    await dialog.waitFor({ state: 'detached' })
    await until(() => focused(narrow ? panel : field))
    check(
      close,
      !changes &&
        s.frames === 2 &&
        (await confirmed(ctx)) &&
        !(await panel.locator('.paste-backdrop').count()),
      (close === 'W23-224' ? '取消按钮' : close === 'W23-225' ? '遮罩' : 'Escape') +
        '关闭预览并恢复终端焦点，未输入或保存偏好',
    )
  }
  let intercepted = false
  const direct = await input(ctx, s, '\t', async () => {
    intercepted = await paste(field, '\t')
  })
  await until(() => confirmed(ctx))
  check(
    'W23-216',
    intercepted && direct && s.frames === 3 && !(await dialog.count()),
    '原生粘贴事件只提取纯文本，制表符直接送一次，不追加回车',
  )
  await paste(field, '☆\n☆')
  await dialog.waitFor()
  const preview = await dialog.locator('pre').evaluate((el) => el.textContent === '☆\n☆')
  const sent = await input(ctx, s, '☆\r☆', () => activate(button(dialog, '原样发送')))
  await dialog.waitFor({ state: 'detached' })
  await until(() => confirmed(ctx))
  check(
    'W23-223',
    preview &&
      sent &&
      !changes &&
      s.frames === 4 &&
      s.bytes === 12 &&
      (await page.evaluate(() => !window.fixtureState.writes)),
    '未勾选跳过提示，明确确认才按 xterm 语义送一帧，内部换行转为回车且末尾不额外追加。未核对勾选后的 H016 写入',
  )
}
await probe(async (ctx) => {
  if (!ctx.enabled) return
  const s = await attach(ctx)
  await buttons(ctx, s)
  await preview(ctx, s)
})
