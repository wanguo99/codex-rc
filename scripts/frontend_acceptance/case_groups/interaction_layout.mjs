import { check } from './check.mjs'

const stack = (p) => p.locator('.interaction-window-stack')
const compact = (p) => p.locator('.interaction-window-stack.interaction-compact').count()
const previews = (p) => p.locator('.interaction-stack-preview').count()
const button = (p, name) => p.getByRole('button', { name, exact: true })
const measurements = (p) =>
  stack(p).evaluate((el) =>
    ['width', 'left', 'bottom', 'max-height'].map((name) =>
      parseFloat(el.style.getPropertyValue('--interaction-' + name)),
    ),
  )
const rect = (locator) =>
  locator.evaluate((el) => {
    const { top, bottom, left, width } = el.getBoundingClientRect()
    return [top, bottom, left, width]
  })

export async function attachment(p, tick) {
  const before = await measurements(p)
  const editor = p.locator('.composer-input')
  const preview = p.locator('.attachment-preview')
  const [y] = await rect(preview)
  const [top] = await rect(editor)
  const css = await preview.evaluate((el) => {
    const original = el.style.cssText
    el.className = 'attachment-error'
    el.style.position = 'fixed'
    el.style.top = '530px'
    window.props.layoutKey = 'attachment-error'
    return original
  })
  await tick(p)
  check(
    'W18-586',
    [y, top, before, await measurements(p)],
    [650, 674, [420, 160, 178, 500], [420, 160, 298, 500]],
  )
  await p.locator('.attachment-error').evaluate((el, css) => {
    el.className = 'attachment-preview'
    el.style.cssText = css
    window.props.layoutKey = 'attachment-restore'
  }, css)
  await tick(p)
}
export async function editor(p, reading) {
  if (reading) {
    check(
      'W18-585',
      [await measurements(p), (await rect(stack(p)))[1], (await rect(p.locator('.reader-lifecycle')))[0]],
      [[480, 200, 568, 244], 252, 260],
    )
    check('W18-602', [await compact(p), await previews(p)], [1, 1])
  } else {
    check(
      'W18-584',
      [await measurements(p), (await rect(stack(p)))[1], (await rect(p.locator('.composer-input')))[0]],
      [[420, 160, 178, 500], 642, 650],
    )
  }
}
export async function answer(p, fitted) {
  if (fitted) {
    check(
      'W18-596',
      [await measurements(p), await p.locator('.interaction-answer-in-workspace').count()],
      [[404, 8, 8, 254], 1],
    )
  } else {
    check(
      'W18-594',
      [await measurements(p), await p.locator('.interaction-answer-in-workspace').count()],
      [[424, 8, 8, 290], 1],
    )
    check('W18-601', [p.viewportSize().height, await compact(p), await previews(p)], [306, 1, 0])
  }
}
export async function list(p, space) {
  const initial = await space()
  check(
    'W18-603',
    [
      initial > 0,
      initial === (await stack(p).evaluate((el) => Math.ceil(el.getBoundingClientRect().height))),
    ],
    [true, true],
  )
  // Force a genuinely different stack height while its list is still mounted.
  const replacement = initial > 60 ? 54 : 26
  await stack(p).evaluate((el, height) => {
    el.style.height = height + 'px'
  }, replacement)
  await p.waitForFunction(
    (height) =>
      parseFloat(document.querySelector('.thread-list').style.getPropertyValue('--list-dock-height')) ===
      height,
    replacement,
  )
  check(
    'W18-604',
    [initial !== replacement, await space(), await stack(p).evaluate((el) => el.offsetHeight)],
    [true, replacement, replacement],
  )
}
export async function removed(p, space, t, component, setup, tick, question) {
  check(
    'W18-605',
    [
      await space(),
      await stack(p).count(),
      await p.locator('.thread-list').evaluate((el) => el.style.getPropertyValue('--list-dock-height')),
    ],
    [0, 0, ''],
  )
  await keepVisible(t, component, setup, tick, question)
}

export async function option(p, target) {
  const bounds = await target.evaluate((el) => {
    const area = el.closest('.inline-interaction-body,.dialog-body').getBoundingClientRect()
    const item = el.getBoundingClientRect()
    const top = window.visualViewport.offsetTop
    const bottom = top + window.visualViewport.height
    return [
      el === document.activeElement,
      item.top >= Math.max(top, area.top) - 1,
      item.bottom <= Math.min(bottom, area.bottom) + 1,
      window.scrollY,
      window.calls,
    ]
  })
  check('W18-595', bounds, [true, true, true, 0, []])
}
export async function abort(p, inline) {
  if (inline) return
  check(
    'W18-618',
    await p.evaluate(() => [
      window.signals.at(-1).aborted,
      document.querySelectorAll('.interaction-window-stack').length,
      window.sends,
    ]),
    [true, 0, []],
  )
}

// Feed the actual layout-key dimensions of the dock port. The workspace's
// surrounding menu actions have their own browser cases. Here each synthetic
// column changes independently, with no resize event for a position-only change.
async function column(p, tick, layout, left, top, width) {
  await p.evaluate(
    ({ layout, left, top, width }) => {
      const editor = document.querySelector('.composer-input')
      Object.assign(editor.style, { left: left + 'px', top: top + 'px', width: width + 'px' })
      window.props.layoutKey = layout.join(':')
    },
    { layout, left, top, width },
  )
  await tick(p)
  return measurements(p)
}

export async function geometry(t, component, setup, tick, approval, question) {
  const p = await component(t)
  await p.evaluate(trackGeometryListeners)
  await p.evaluate(() => {
    window.layoutObservers = new Set()
    window.ResizeObserver = class extends window.ResizeObserver {
      observe(el, options) {
        if (el === document.documentElement) window.layoutObservers.add(this)
        return super.observe(el, options)
      }
      disconnect() {
        window.layoutObservers.delete(this)
        return super.disconnect()
      }
    }
  })
  await setup(p, false, [question()])
  await tick(p)
  check('W18-587', await measurements(p), [560, 360, 8, 500])
  await p.evaluate(() => {
    const host = document.createElement('div')
    host.className = 'composer'
    host.style.cssText = 'all:initial;position:fixed;top:0;left:0'
    const editor = document.createElement('div')
    editor.className = 'composer-input'
    editor.style.cssText = 'all:initial;display:block;position:fixed;height:36px'
    window.measureCount = 0
    const original = editor.getBoundingClientRect.bind(editor)
    editor.getBoundingClientRect = () => {
      window.measureCount++
      return original()
    }
    host.append(editor)
    document.body.append(host)
  })
  const key = ['session-a', false, false, false, false, false, true, 360, 0, false]
  await column(p, tick, key, 120, 520, 700)
  key[0] = 'session-b'
  check('W18-588', await column(p, tick, key, 260, 490, 700), [560, 330, 338, 474])
  key[7] = 420
  check('W18-589', await column(p, tick, key, 300, 510, 440), [440, 300, 318, 494])
  await p.setViewportSize({ width: 390, height: 750 })
  key[2] = key[3] = true
  check('W18-590', await column(p, tick, key, 0, 560, 390), [374, 8, 198, 500])
  await p.setViewportSize({ width: 1280, height: 820 })
  key[2] = key[3] = false
  key[4] = true
  check('W18-591', await column(p, tick, key, 0, 690, 1280), [560, 360, 138, 500])
  key[5] = true
  check('W18-592', await column(p, tick, key, 0, 435, 1280), [560, 360, 393, 419])
  key[9] = true
  check('W18-593', await column(p, tick, key, 0, 465, 1280), [560, 360, 363, 449])
  await tick(p)
  const scroll = async (where, top) => {
    await p.evaluate(
      ({ where, top }) => {
        window.measureCount = 0
        document.querySelector('.composer-input').style.top = top + 'px'
        const node =
          where === 'window'
            ? window
            : where === 'visual'
              ? window.visualViewport
              : document.querySelector('.dialog-body')
        for (let i = 0; i < 5; i++) node.dispatchEvent(new Event('scroll'))
      },
      { where, top },
    )
    await tick(p)
    await tick(p)
    return [(await measurements(p))[2], await p.evaluate(() => window.measureCount)]
  }
  check(
    'W18-615',
    [await scroll('dialog', 476), await scroll('window', 476), await scroll('visual', 488)],
    [
      [363, 0],
      [352, 2],
      [340, 2],
    ],
  )
  await p.evaluate(() => {
    const editor = document.querySelector('.composer-input')
    window.measureCount = 0
    for (const width of [660, 550, 440]) editor.style.width = width + 'px'
  })
  await p.waitForFunction(
    () =>
      document.querySelector('.interaction-window-stack').style.getPropertyValue('--interaction-width') ===
      '432px',
  )
  await tick(p)
  check(
    'W18-616',
    [await measurements(p), await p.evaluate(() => window.measureCount)],
    [[432, 8, 340, 472], 1],
  )
  const active = await p.evaluate(() => [
    new Set(
      window.geometryHandlers.map(
        ({ node, type }) => [window, document, window.visualViewport].indexOf(node) + type,
      ),
    ).size,
    window.layoutObservers.size,
  ])
  await p.evaluate(() => {
    window.dispatchEvent(new Event('scroll'))
    window.mountedApp.unmount()
    window.measureCount = 0
    if (window.fireAfterUnmount()) throw new Error('W18-618 listener called after unmount')
    window.dispatchEvent(new Event('resize'))
    window.visualViewport.dispatchEvent(new Event('scroll'))
  })
  await tick(p)
  check(
    'W18-618',
    [
      active,
      await p.evaluate(() => [
        window.geometryHandlers.length,
        window.layoutObservers.size,
        window.measureCount,
      ]),
    ],
    [
      [8, 1],
      [0, 0, 0],
    ],
  )

  const command = { ...approval, command: '示例命令', cwd: '/fixture' }
  await p.evaluate(() => document.querySelector('.composer').remove())
  for (const [id, width, height, expected] of [
    ['W18-599', 440, 204, 188],
    ['W18-600', 560, 160, 144],
  ]) {
    await p.setViewportSize({ width, height })
    await setup(p, false, [command, question()])
    await button(p, '查看详情').click()
    await p.locator('.request-full-body').waitFor()
    await tick(p)
    check(
      id,
      [await measurements(p), await compact(p), await previews(p)],
      [[width - 16, 8, 8, expected], 1, 0],
    )
  }
}

export async function keepVisible(t, component, setup, tick, question) {
  const p = await component(t, { viewport: { width: 390, height: 352 } })
  const choices = Array.from({ length: 14 }, (_, n) => ({ label: '选项' + n }))
  await setup(p, false, [
    question('scroll', {
      questions: [{ id: 'scroll', question: '长问题', header: '补充', isOther: true, options: choices }],
    }),
  ])
  await button(p, '输入').click()
  await p.locator('.question input').waitFor()
  const scroll = async (above) => {
    const initial = await p.evaluate((above) => {
      const input = document.querySelector('.question input')
      const list = input.closest('.question-list')
      const body = list.closest('.dialog-body')
      if (above) {
        const after = document.createElement('div')
        after.style.cssText = 'height:600px;flex:none'
        list.append(after)
      }
      body.scrollTop = above ? body.scrollHeight : 0
      const box = body.getBoundingClientRect()
      const rect = input.getBoundingClientRect()
      const old = body.scrollTop
      if (above) window.visualViewport.dispatchEvent(new Event('scroll'))
      else input.focus({ preventScroll: true })
      return [above ? rect.bottom < box.top : rect.top > box.bottom, old, window.scrollY]
    }, above)
    await tick(p)
    await tick(p)
    const after = await p.evaluate(
      ([above, before, scrollY]) => {
        const input = document.querySelector('.question input')
        const body = input.closest('.dialog-body')
        const submit = body.querySelector('.question-list>button')
        const box = body.getBoundingClientRect()
        return [
          document.activeElement === input,
          above ? body.scrollTop < before : body.scrollTop > before,
          input.getBoundingClientRect().top >= box.top - 1,
          submit.getBoundingClientRect().bottom <= box.bottom + 1,
          window.scrollY === scrollY,
          window.sends.length,
        ]
      },
      [above, initial[1], initial[2]],
    )
    return [initial[0], ...after]
  }
  const expected = [true, true, true, true, true, true, 0]
  const lower = await scroll(false)
  check('W18-597', lower, expected)
  check('W18-617', lower.slice(1), expected.slice(1))
  check('W18-598', await scroll(true), expected)
}

// Instrument the native registrations. Aborting a signal removes a listener
// internally without calling an overridden removeEventListener.
export function trackGeometryListeners() {
  window.geometryHandlers = []
  let late = false
  let calls = 0
  const events = [
    [window, ['resize', 'scroll', 'blur']],
    [window.visualViewport, ['resize', 'scroll']],
    [document, ['pointerup', 'pointercancel', 'focusin']],
  ]
  for (const [node, types] of events) {
    const add = node.addEventListener.bind(node)
    const remove = node.removeEventListener.bind(node)
    const find = (type, fn, opts) =>
      window.geometryHandlers.find(
        (row) =>
          row.node === node &&
          row.type === type &&
          row.fn === fn &&
          row.capture === (opts === true || !!opts?.capture),
      )
    const forget = (entry) => {
      window.geometryHandlers = window.geometryHandlers.filter((row) => row !== entry)
    }
    node.addEventListener = (type, fn, opts) => {
      if (!types.includes(type) || !fn || opts?.signal?.aborted) return add(type, fn, opts)
      const known = find(type, fn, opts)
      if (known) return add(type, known.wrapped, opts)
      const entry = { node, type, fn, capture: opts === true || !!opts?.capture }
      entry.wrapped = function (event) {
        if (late) calls++
        if (opts?.once) forget(entry)
        if (typeof fn === 'function') return fn.call(this, event)
        return fn.handleEvent(event)
      }
      add(type, entry.wrapped, opts)
      window.geometryHandlers.push(entry)
      opts?.signal?.addEventListener('abort', () => forget(entry), { once: true })
    }
    node.removeEventListener = (type, fn, opts) => {
      const entry = find(type, fn, opts)
      if (!entry) return remove(type, fn, opts)
      remove(type, entry.wrapped, opts)
      forget(entry)
    }
  }
  window.fireAfterUnmount = () => {
    late = true
    for (const [node, types] of events) {
      for (const type of types) node.dispatchEvent(new Event(type))
    }
    return calls
  }
}
