import assert from 'node:assert/strict'
import { button, check, narrow } from './registry_fixture.mjs'
import { attach, confirmed, input, probe, until } from './terminal_probe.mjs'

async function run(ctx) {
  if (!ctx.enabled) return
  assert.ok(narrow, 'Use --simulation --narrow')
  const { page, panel, activate } = ctx
  const s = await attach(ctx)
  const field = panel.locator('.native-input')
  const tap = (name) => activate(button(panel, name))
  const active = () => field.evaluate((el) => el === document.activeElement && !el.value)
  const reading = () => panel.locator('.terminal-keyboard.read').isVisible()
  async function system() {
    if (await reading()) await tap('系统键盘')
    await until(active)
  }
  async function sent(bytes, perform) {
    const one = await input(ctx, s, bytes, perform)
    await until(() => confirmed(ctx))
    return one && !s.closed && ctx.streams.length === 1
  }
  const setup = await field.evaluate((el) => {
    const styles = getComputedStyle(el)
    return (
      el.rows === 1 &&
      el.tabIndex === -1 &&
      !el.disabled &&
      !el.spellcheck &&
      ['autocomplete', 'autocorrect', 'autocapitalize'].every((k) => el.getAttribute(k) === 'off') &&
      el.inputMode === 'text' &&
      styles.pointerEvents === 'none' &&
      styles.fontSize === '16px' &&
      styles.opacity === '0' &&
      el.clientHeight === 1 &&
      el.clientWidth === 1
    )
  })
  check(
    'W23-154',
    setup && (await reading()) && !(await active()),
    '紧凑原生字段单行、16 像素字号、透明单像素、无自动改写或 Tab 和触摸命中，初始未激活',
  )
  await field.evaluate((el) => {
    el.value = '候'
  })
  await system()
  check(
    'W23-152',
    (await active()) && (await panel.locator('.terminal-keyboard.system').isVisible()) && !s.frames,
    '从阅读点击系统键盘，清空旧候选并聚焦原生字段。未验证设备软键盘',
  )
  await tap('更多按键')
  await tap('Ctrl')
  await field.evaluate((el) => {
    el.value = '候'
  })
  await tap('收起键盘')
  check(
    'W23-153',
    (await reading()) &&
      (await field.evaluate((el) => !el.value && el !== document.activeElement)) &&
      !(await button(panel, 'Alt').count()) &&
      !s.frames,
    '收起系统键盘，清空暂存和附加行并失焦，不提交候选',
  )
  await system()
  const ignored = await field.evaluate((el) => {
    return (
      ['Enter', 'Backspace', 'c'].every((key) => {
        const ev = new KeyboardEvent('keydown', {
          bubbles: true,
          cancelable: true,
          key,
          ctrlKey: key === 'c',
        })
        Object.defineProperty(ev, 'keyCode', { value: 229 })
        return el.dispatchEvent(ev)
      }) &&
      el.dispatchEvent(
        new KeyboardEvent('keydown', { bubbles: true, cancelable: true, key: 'Enter', isComposing: true }),
      )
    )
  })
  check(
    'W23-159',
    ignored && !s.frames && (await confirmed(ctx)),
    '原生字段收到键码 229 的回车、退格、控制字母及组合按键，保留默认处理且不送控制字节',
  )
  await field.evaluate((el) => {
    el.dispatchEvent(new CompositionEvent('compositionstart', { bubbles: true }))
    el.value = '候'
    el.dispatchEvent(new CompositionEvent('compositionend', { bubbles: true }))
    el.blur()
  })
  await until(reading)
  check(
    'W23-160',
    (await field.evaluate((el) => !el.value && el !== document.activeElement)) &&
      !s.frames &&
      (await confirmed(ctx)),
    '合成结束后同轮失焦，零延时提交被取消，候选清空并返回阅读',
  )
  await system()
  await field.evaluate((el) => {
    el.dispatchEvent(new CompositionEvent('compositionstart', { bubbles: true }))
    el.value = '候'
    el.dispatchEvent(new CompositionEvent('compositionend', { bubbles: true }))
    el.closest('section')
      .querySelector('.screen')
      .dispatchEvent(new FocusEvent('focusout', { bubbles: true }))
  })
  check(
    'W23-161',
    (await active()) && !s.frames && (await confirmed(ctx)),
    '合成终端显示区域失焦，取消待提交候选并清空暂存，系统键盘仍聚焦',
  )
  check(
    'W23-155',
    (await sent('☆', () => field.fill('☆'))) && (await active()),
    '系统输入框提交普通 Unicode 字符，以原 UTF-8 字节传入并清空字段',
  )
  const dialog = panel.getByRole('dialog', { name: '确认粘贴', exact: true })
  await field.fill('☆\n☆')
  await dialog.waitFor()
  check(
    'W23-156',
    s.frames === 1 &&
      (await dialog.locator('pre').evaluate((el) => el.textContent === '☆\n☆')) &&
      (await confirmed(ctx)),
    '手机字段含换行时遵循系统粘贴策略，先显示原文，预览未发送',
  )
  await activate(button(dialog, '取消'))
  await dialog.waitFor({ state: 'detached' })
  await system()
  await page.evaluate(() => {
    navigator.clipboard.readText = async () => {
      window.fixtureState.reads++
      return new Promise((resolve) => {
        window.resolvePaste = () => resolve('late')
      })
    }
  })
  await tap('粘贴')
  await page.waitForFunction(() => !!window.resolvePaste)
  await field.evaluate((el) => {
    el.dispatchEvent(new CompositionEvent('compositionstart', { bubbles: true }))
    el.value = '候'
    el.dispatchEvent(new InputEvent('input', { bubbles: true, isComposing: true, data: el.value }))
    window.resolvePaste()
  })
  check(
    'W23-157',
    (await field.evaluate((el) => el.value === '候' && el === document.activeElement)) &&
      (await confirmed(ctx)) &&
      s.frames === 1,
    '原生合成开始后保留中间候选，先前挂起的剪贴板结果不能进入通道',
  )
  const before = await sent('☆', () =>
    field.evaluate((el) => {
      el.value = '☆'
      el.dispatchEvent(new InputEvent('input', { bubbles: true, data: el.value }))
      el.dispatchEvent(new CompositionEvent('compositionend', { bubbles: true, data: el.value }))
    }),
  )
  await until(active)
  const after = await sent('☆', () =>
    field.evaluate((el) => {
      el.dispatchEvent(new CompositionEvent('compositionstart', { bubbles: true }))
      el.value = '候'
      el.dispatchEvent(new CompositionEvent('compositionend', { bubbles: true, data: '☆' }))
      el.value = '☆'
      el.dispatchEvent(new InputEvent('input', { bubbles: true, data: el.value }))
    }),
  )
  await until(active)
  check(
    'W23-158',
    before && after && s.frames === 3 && s.bytes === 9,
    '合成最终 input 分别在 compositionend 前、后到达，每次都只提交一个最终字，未发送候选中间值',
  )
  check(
    'W23-257',
    s.frames === 3 && !(await dialog.count()) && (await page.evaluate(() => window.fixtureState.reads === 1)),
    '组合结束后仍未补发更早读回的旧粘贴，也未产生预览',
  )
  for (const [id, type] of [
    ['W23-162', 'insertFromPaste'],
    ['W23-163', 'insertFromDrop'],
  ]) {
    let handled = false
    const immediate = await sent('k', async () => {
      handled = await field.evaluate(
        (el, inputType) =>
          !el.dispatchEvent(
            new InputEvent('beforeinput', { bubbles: true, cancelable: true, inputType, data: 'k' }),
          ),
        type,
      )
    })
    const forwarded = await field.evaluate(
      (el, inputType) =>
        el.dispatchEvent(
          new InputEvent('beforeinput', { bubbles: true, cancelable: false, inputType, data: 'z' }),
        ),
      type,
    )
    const late = await sent('z', () => field.fill('z'))
    check(
      id,
      immediate && handled && forwarded && late && (await active()),
      '合成 ' + type + ' 可取消时只提交一次并阻止默认动作，不可取消时保留给后续 input 提交一次',
    )
  }
  const mappings = [
    ['deleteContentBackward', '\x7f'],
    ['deleteContentForward', '\x1b[3~'],
    ['insertLineBreak', '\r'],
    ['insertParagraph', '\r'],
    ['Enter', '\r'],
    ['Backspace', '\x7f'],
    ['Escape', '\x1b'],
    ['Tab', '\t'],
    ['ArrowUp', '\x1b[A'],
    ['ArrowDown', '\x1b[B'],
    ['ArrowLeft', '\x1b[D'],
    ['ArrowRight', '\x1b[C'],
  ]
  for (const [index, [name, code]] of mappings.entries()) {
    await system()
    let handled = false
    const ordered = await sent(['k', code], async () => {
      handled = await field.evaluate(
        (el, { name, before }) => {
          el.value = 'k'
          const event = before
            ? new InputEvent('beforeinput', { bubbles: true, cancelable: true, inputType: name })
            : new KeyboardEvent('keydown', { bubbles: true, cancelable: true, key: name })
          return !el.dispatchEvent(event)
        },
        { name, before: index < 4 },
      )
    })
    const enter = code === '\r'
    check(
      'W23-' + (164 + index),
      handled &&
        ordered &&
        (enter ? (await reading()) && !(await active()) : await active()) &&
        (await field.evaluate((el) => el.value.length === 0)),
      '合成 ' +
        name +
        ' 拦截默认动作，先提交暂存，再发送对应控制序列。' +
        (enter ? '回车后原生输入框失焦，恢复阅读' : '系统输入仍聚焦'),
    )
  }
  assert.ok(s.frames === 31 && s.bytes === 48)
}
await probe(run)
