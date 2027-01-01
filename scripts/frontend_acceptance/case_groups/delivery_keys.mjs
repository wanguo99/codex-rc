import { check } from './check.mjs'

const active = (el) => el.evaluate((node) => node === document.activeElement)
export async function hint(input, writes, index) {
  check(
    'W17-012',
    [await input.getAttribute('placeholder'), await input.getAttribute('enterkeyhint'), writes.length],
    ['Enter 发送 · Shift+Enter 换行', 'send', index],
  )
}
export async function sent(key, index, body, text, input, writes) {
  const [newTurn, supplement] = {
    Enter: ['W17-025'],
    'Control+Enter': ['W17-026', 'W17-030'],
    'Meta+Enter': ['W17-027', 'W17-031'],
    'Alt+Enter': ['W17-028', 'W17-032'],
  }[key]
  const id = index ? supplement : newTurn
  if (id) {
    check(
      id,
      [
        writes.length,
        writes[index].action,
        body.expectedTurnId,
        body.text,
        !!body.operationId,
        body.followCurrent,
      ],
      [index + 1, 'message', index ? 'fixture-active' : null, text, true, undefined],
    )
  }
  check('W17-049', [await active(input), await input.inputValue(), writes.length], [true, '', index + 1])
}
export async function touch(opts, page, input) {
  const id = { 390: 'W17-047', 1100: 'W17-048' }[opts.viewport.width]
  check(
    id,
    [
      await active(input),
      await page.locator('.message.user').filter({ hasText: '手机回车' }).count(),
      await input.inputValue(),
    ],
    [false, 1, ''],
  )
}

export async function guarded(input, page, handled, dialog, writes, tick) {
  const draft = await input.inputValue()
  const variants = [
    ['W17-034', 'W17-182', { repeat: true }],
    ['W17-036', 'W17-183', { isComposing: true }],
    ['W17-037', 'W17-184', { keyCode: 229 }],
    ['W17-035', 'W17-185', { cancelled: true }],
  ]
  for (const [index, [enter, escape, flags]] of variants.entries()) {
    for (const key of ['Enter', 'Escape']) {
      const blocked = await input.evaluate(
        (el, { key, flags }) => {
          const event = new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true, ...flags })
          if (flags.cancelled) event.preventDefault()
          el.dispatchEvent(event)
          return event.defaultPrevented
        },
        { key, flags },
      )
      await tick(page)
      const prevented = !!flags.cancelled
      const isEnter = key === 'Enter'
      check(
        isEnter ? enter : escape,
        [handled[index + (isEnter ? 0 : 4)], blocked, await dialog.count(), await input.inputValue(), writes],
        [prevented, prevented, 0, draft, []],
      )
    }
  }
}
export async function muted(input, page, writes) {
  check(
    'W17-011',
    [
      await input.getAttribute('placeholder'),
      await input.inputValue(),
      await page.locator('button.send').isDisabled(),
      writes,
    ],
    ['暂不可发送 · Shift+Enter 换行', '暂缓\n', true, []],
  )
}
export async function modifiers(input, dialog, writes) {
  for (const [id, key] of [
    ['W17-178', 'Control'],
    ['W17-179', 'Alt'],
    ['W17-180', 'Meta'],
    ['W17-181', 'Shift'],
  ]) {
    await input.press(key + '+Escape')
    check(id, [await dialog.count(), await input.inputValue(), writes], [0, '保留编辑', []])
  }
}
export async function entered(input, dialog, writes) {
  check('W17-172', [await dialog.isVisible(), await input.inputValue(), writes], [true, '保留编辑', []])
}
export async function tab(cancel, writes) {
  check('W17-196', [await active(cancel), writes], [true, []])
}
export async function body(input, dialog, writes) {
  check('W17-174', [await dialog.isVisible(), await input.inputValue(), writes], [true, '保留编辑', []])
}
export async function owners(guards, workbench, start, button) {
  for (const [id, index] of [
    ['W17-186', 2],
    ['W17-187', 6],
    ['W17-188', 1],
    ['W17-189', 3],
    ['W17-191', 0],
    ['W17-192', 9],
  ]) {
    check(id, [guards[index], guards[8]], [false, true])
  }
  // The archived test uses keyboard cancel and a synthetic double click.
  // Exercise each single desktop button separately against a running turn.
  await workbench(
    async ({ page, open, input, commandWrites }) => {
      await open()
      await input.fill('保留编辑')
      const stop = button(page, '■ 停止')
      const modal = page.getByRole('dialog', { name: '停止当前任务？' })
      await stop.click()
      await button(modal, '取消').click()
      await modal.waitFor({ state: 'hidden' })
      await page.waitForFunction(() => document.activeElement?.classList.contains('composer-stop'))
      check(
        'W17-197',
        [await active(stop), await stop.isEnabled(), await input.inputValue(), commandWrites],
        [true, true, '保留编辑', []],
      )
      await stop.click()
      const submitted = page.waitForRequest('**/targets/east/threads/shared/interrupt')
      await button(modal, '确认停止').click()
      const sent = await submitted
      await stop.waitFor({ state: 'hidden' })
      await page.locator('.attach-button:enabled').waitFor()
      check(
        'W17-206',
        [
          sent.method(),
          sent.postDataJSON().expectedTurnId,
          await modal.count(),
          commandWrites.map((x) => x.action),
        ],
        ['POST', 'steady', 0, ['interrupt']],
      )
      check(
        'W17-168',
        [await stop.count(), await input.inputValue(), commandWrites.length],
        [0, '保留编辑', 1],
      )
    },
    {},
    start,
  )
}
export async function duplicate(modal, page, writes) {
  check(
    'W17-210',
    [
      writes.map((r) => [r.action, r.body.expectedTurnId]),
      await modal.count(),
      await page.locator('.composer-stop').count(),
    ],
    [[['interrupt', 'steady']], 0, 0],
  )
}

export async function retry(dialog, cancel, input, writes) {
  check('W17-147', [await dialog.isVisible(), await input.inputValue(), writes.length], [true, '独立文字', 1])
  check(
    'W17-148',
    [
      (await dialog.locator('.dialog-body').innerText()).includes('将用原消息和附件开始新一轮。'),
      writes[0].body.text,
    ],
    [true, '重发候选'],
  )
  check('W17-150', [await active(cancel), await cancel.isEnabled(), writes.length], [true, true, 1])
}
export async function focus(direction, to, from, writes) {
  const id = direction === 'forward' ? 'W17-151' : 'W17-152'
  check(id, [await active(to), await active(from), writes.length], [true, false, 1])
}
export async function cancel(key, retry, fail, input, writes) {
  const id = key === 'Escape' ? 'W17-154' : 'W17-155'
  check(
    id,
    [await retry.count(), await active(fail), await input.inputValue(), writes.length],
    [0, true, '独立文字', 1],
  )
}
export async function retired(cause, page, thread, box, writes) {
  const [id, state] = {
    'turn replaced': ['W17-203', thread.activeTurnId === 'new-task'],
    'mobile list': ['W17-204', !(await page.locator('.chat').isVisible())],
    uncertain: ['W17-205', thread.pendingUncertain],
  }[cause]
  check(id, [state, await box.isVisible(), writes], [true, false, []])
}
