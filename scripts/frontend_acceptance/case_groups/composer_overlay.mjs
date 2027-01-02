import { check } from './check.mjs'

export async function conflict(page, name, editor, ops, before, alert, state, writes) {
  const [id, items] = {
    删除: ['W15-200', ['条目甲', '条目丙']],
    清空: ['W15-201', []],
    重排: ['W15-202', ['条目乙', '条目甲', '同步项2']],
  }[name]
  const current = ['条目甲', '条目乙', '同步项' + (before + 1)]
  check(
    id,
    [
      ops.slice(before),
      state.revision,
      state.items,
      await page.locator('.template-choice').allTextContents(),
      await editor.inputValue(),
      await alert.isVisible(),
      writes,
    ],
    [[{ revision: before, items }], before + 1, current, current, '待维护内容', true, []],
  )
}

export async function expired(option) {
  // A pointer that left before capture must not install an event listener,
  // arm a delayed drag or dispatch a synthetic send.
  for (const failure of [null, 'NotFoundError', 'InvalidStateError']) {
    const result = await option.evaluate((el, failure) => {
      const setTimeout = window.setTimeout
      const listen = EventTarget.prototype.addEventListener
      let attempts = 0,
        armed = 0,
        installed = 0
      el.setPointerCapture = () => {
        attempts++
        if (failure) throw new DOMException('expired', failure)
      }
      el.hasPointerCapture = () => false
      window.setTimeout = (fn, ms, ...args) => {
        if (ms === 350) armed++
        return setTimeout(fn, ms, ...args)
      }
      EventTarget.prototype.addEventListener = function (type, ...args) {
        if (
          [
            'pointermove',
            'pointerup',
            'pointercancel',
            'lostpointercapture',
            'touchmove',
            'contextmenu',
          ].includes(type)
        )
          installed++
        return listen.call(this, type, ...args)
      }
      try {
        el.dispatchEvent(
          new PointerEvent('pointerdown', {
            pointerId: 42,
            pointerType: 'touch',
            isPrimary: true,
            bubbles: true,
            cancelable: true,
            button: 0,
          }),
        )
        return [attempts, armed, installed, window.calls]
      } finally {
        window.setTimeout = setTimeout
        EventTarget.prototype.addEventListener = listen
        delete el.setPointerCapture
        delete el.hasPointerCapture
      }
    }, failure)
    check('W15-203', result, [1, 0, 0, []])
  }
}
export async function suppress(after, finish, panel) {
  const id = { pointerup: 'W15-204', pointercancel: 'W15-205' }[finish]
  check(id, [after, await panel.isVisible()], [[false, false, []], true])
}
export async function rearm(page, finish) {
  const id = { pointerup: 'W15-204', pointercancel: 'W15-205' }[finish]
  check(id, await page.evaluate(() => window.calls), [['sendTemplate', '示例一']])
}
export async function visible(list, panel, chat, choice, input, writes) {
  const id = list ? 'W15-215' : 'W15-217'
  check(
    id,
    [
      await panel.isVisible(),
      await chat.isVisible(),
      await choice.getAttribute('aria-disabled'),
      await input.isVisible(),
      writes,
    ],
    [true, !list, 'false', false, []],
  )
}
export async function sent(list, panel, input, text, writes) {
  const id = list ? 'W15-216' : 'W15-218'
  check(
    id,
    [
      await panel.isVisible(),
      await input.inputValue(),
      writes.map((x) => [x.action, x.body.text, !!x.body.operationId]),
    ],
    [false, '仅作草稿保留', [['message', text, true]]],
  )
}

export function move(modifier, modifiers, down, state, writes) {
  const [up, next] = {
    Shift: ['W15-219', 'W15-223'],
    Control: ['W15-220', 'W15-224'],
    Alt: ['W15-221', 'W15-225'],
    Meta: ['W15-222', 'W15-226'],
  }[modifier]
  const revision = modifiers.indexOf(modifier) * 2 + (down ? 1 : 2)
  check(
    down ? next : up,
    [state.items, state.revision, writes],
    [down ? ['第二条', '账号收藏'] : ['账号收藏', '第二条'], revision, []],
  )
}
export async function status(kind, open, fold, overlay, writes) {
  const [expand, collapse] = { prompt: ['W15-228', 'W15-229'], image: ['W16-240', 'W16-241'] }[kind]
  check(
    open ? expand : collapse,
    [
      await fold.getAttribute('aria-expanded'),
      await fold.evaluate((el) => el === document.activeElement),
      await overlay.isVisible(),
      writes,
    ],
    [String(open), true, true, []],
  )
}
export async function escape(overlay, stop, writes) {
  check('W17-190', [await overlay.isVisible(), await stop.count(), writes], [true, 0, []])
}
