// A second real browser context owns each intervening edit. No response is mocked.
import assert from 'node:assert/strict'
import { isDeepStrictEqual as same } from 'node:util'
import { engine } from '../../frontend/tests/fixture-browser.mjs'
import { api, narrow, password, origin, button, login, fixture, pair, check } from './registry_fixture.mjs'

const endpoint = api + 'prompts'
const labels = ['合成甲', '合成乙', '合成丙']
const draft = '合成未保存文字'
const up = 'ArrowUp'
const down = 'ArrowDown'
const state = { revision: 0, items: [] }

function exchange(items, index, key) {
  const next = [...items]
  const dest = key.endsWith(up) ? index - 1 : index + 1
  assert.ok(items[index] && items[dest])
  next.splice(dest, 0, ...next.splice(index, 1))
  return next
}
async function device(visit) {
  let allowed
  await fixture(
    narrow,
    async (page, writes, activate) => {
      const requests = []
      page.on('request', (r) => {
        if (r.url() === endpoint) requests.push(r.method())
      })
      const wait = (method) =>
        page.waitForResponse((r) => r.url() === endpoint && r.request().method() === method)
      const panel = page.getByRole('dialog', { name: '常用提示词', exact: true })
      const choices = panel.locator('.template-choice')
      const editor = panel.getByLabel('新的常用提示词')
      const add = panel.locator('.template-add')
      const remove = button(panel, '移除常用提示词')
      const clear = button(panel, '清空常用提示词')
      const problem = panel.getByRole('alert')
      const cold = page
        .locator('.thread-entry')
        .filter({ has: page.getByText('alpha history', { exact: true }) })
      async function historical() {
        await activate(cold.locator('.thread-row'))
        await button(page, '恢复会话').waitFor()
      }
      async function open() {
        const [reply] = await Promise.all([wait('GET'), activate(button(page, '常用提示词'))])
        await panel.locator('.template-add:enabled').waitFor()
        assert.ok(reply.ok() && same(await reply.json(), state))
        return (
          (await panel.getByText(/管理常用提示词/).isVisible()) &&
          !(await page.locator('.composer-editor, button.send, .composer input[type=file]').count()) &&
          (await add.isEnabled()) &&
          same(await choices.allTextContents(), state.items)
        )
      }
      const closed = () => activate(button(panel, '关闭常用提示词'))
      await page.goto(origin)
      const [initial] = await Promise.all([wait('GET'), login(page, 'admin', password, activate)])
      assert.ok(initial.ok() && same(await initial.json(), state))
      await cold.waitFor()
      if (narrow) await historical()
      const available = await open()
      assert.ok(available)
      if (!narrow && !state.revision) {
        check(
          'W15-138',
          available && same(requests, ['GET', 'GET']) && !(await choices.count()),
          '桌面无选中会话，打开管理库只读本账号空数组，可添加，无消息、附件与发送入口',
        )
      }
      let local = structuredClone(state)
      async function save(trigger, items, conflict = false) {
        assert.ok(!allowed && !items.includes(draft) && items.every((x) => labels.includes(x)))
        const marker = requests.length
        allowed = { revision: local.revision, items }
        const [updated, latest] = await Promise.all([wait('PUT'), conflict ? wait('GET') : null, trigger()])
        assert.ok(!allowed && updated.status() === (conflict ? 409 : 200))
        if (conflict) assert.ok(state.revision > local.revision && !same(state.items, items) && latest.ok())
        else {
          assert.deepEqual(local, state)
          state.items = items
          state.revision++
        }
        local = await (latest ?? updated).json()
        assert.deepEqual(local, state)
        if (conflict) await problem.filter({ hasText: '提示词已更新，请核对列表后重新保存。' }).waitFor()
        await page.waitForFunction((expected) => {
          const rows = [...document.querySelectorAll('.template-list .template-choice')]
          return (
            rows.length === expected.length &&
            rows.every((el, i) => el.textContent.trim() === expected[i]) &&
            !document.querySelector('.template-remove:disabled')
          )
        }, state.items)
        return (
          same(requests.slice(marker), conflict ? ['PUT', 'GET'] : ['PUT']) &&
          (await panel.isVisible()) &&
          same(await choices.allTextContents(), state.items) &&
          !writes.some((url) => url.endsWith('/messages')) &&
          (conflict
            ? /提示词已更新，请核对列表后重新保存。/.test(await problem.innerText())
            : !(await problem.count()))
        )
      }
      async function key(index, chord, conflict = false) {
        const row = choices.nth(index)
        const disabled = (await row.getAttribute('aria-disabled')) === 'true'
        await row.evaluate((el) => {
          window.orderChord = null
          const listener = (event) => {
            if (!['ArrowUp', 'ArrowDown'].includes(event.key)) return
            el.removeEventListener('keydown', listener)
            window.orderChord = [
              event.shiftKey && 'Shift',
              event.ctrlKey && 'Control',
              event.altKey && 'Alt',
              event.metaKey && 'Meta',
              event.key,
            ]
              .filter(Boolean)
              .join('+')
          }
          el.addEventListener('keydown', listener)
        })
        const next = exchange(local.items, index, chord)
        const done = await save(() => row.press(chord), next, conflict)
        return disabled && done && (await page.evaluate(() => window.orderChord)) === chord
      }
      async function begin(value) {
        await activate(add)
        await editor.fill(value)
      }
      async function append(value) {
        await begin(value)
        assert.ok(await save(() => activate(button(panel, '添加')), local.items.concat(value)))
        await editor.waitFor({ state: 'detached' })
      }
      async function manageCold() {
        if (!narrow) {
          await closed()
          await historical()
          assert.ok(await open())
        }
        return (
          (await button(page, '恢复会话').isVisible()) &&
          (await remove.first().isEnabled()) &&
          (await choices.first().getAttribute('aria-disabled')) === 'true' &&
          !(await page.locator('.composer-editor,button.send').count())
        )
      }
      await visit({
        page,
        activate,
        panel,
        choices,
        editor,
        remove,
        clear,
        save,
        key,
        append,
        begin,
        manageCold,
      })
      await closed()
      assert.ok(
        !allowed &&
          writes.filter((u) => u === endpoint).length === requests.filter((x) => x === 'PUT').length,
      )
    },
    (req) => {
      if (req.method() !== 'PUT' || req.url() !== endpoint || !allowed || !same(req.postDataJSON(), allowed))
        return false
      allowed = undefined
      return true
    },
  )
}

async function drag({ page, choices, save }) {
  const point = async (index) =>
    choices.nth(index).evaluate((el) => {
      const { x, y, width, height } = el.getBoundingClientRect()
      return { x: x + width * 0.5, y: y + height * 0.5 }
    })
  const from = await point(0),
    to = await point(1)
  const ghost = page.locator('.drag-preview')
  const expected = exchange(state.items, 0, down)
  let result
  if (!narrow) {
    await page.mouse.move(from.x, from.y)
    await page.mouse.down()
    await page.mouse.move(to.x, to.y, { steps: 12 })
    await ghost.waitFor()
    result = await save(() => page.mouse.up(), expected)
  } else {
    const cdp = await page.context().newCDPSession(page)
    const touch = (type, where) =>
      cdp.send('Input.dispatchTouchEvent', { type, touchPoints: where ? [where] : [] })
    try {
      await touch('touchStart', from)
      await ghost.waitFor()
      await touch('touchMove', to)
      result = await save(() => touch('touchEnd'), expected)
    } finally {
      await cdp.detach()
    }
  }
  return (
    result &&
    !(await ghost.count()) &&
    !(await page.locator('[data-drag-slot]').count()) &&
    (await choices.evaluateAll((rows) => rows.every((el) => !el.parentElement.style.order)))
  )
}

await pair(() =>
  device(async (a) => {
    for (const item of labels) await a.append(item)
    if (!narrow) {
      check(
        'W15-196',
        await a.key(0, down),
        '未选择会话时账号条目仍可用下方向键后移，H043 保存相邻新顺序，管理窗保持',
      )
      check(
        'W15-197',
        await a.key(1, up),
        '未选择会话时账号条目仍可用上方向键前移，H043 按新修订保存，未派发消息',
      )
    }
    check(
      'W15-140',
      await a.manageCold(),
      '已加载的历史目录中选择未接入会话，仅有管理动作，条目不可发送，未恢复会话',
    )
    check(
      'W15-171',
      await a.key(1, down),
      '在未接入会话的管理窗按下方向键移动第二项，完整数组相邻换位并保存一次',
    )
    for (const [modifier, upper, lower] of [
      ['Shift', 'W15-219', 'W15-223'],
      ['Control', 'W15-220', 'W15-224'],
      ['Alt', 'W15-221', 'W15-225'],
      ['Meta', 'W15-222', 'W15-226'],
    ]) {
      check(
        upper,
        await a.key(2, modifier + '+' + up),
        modifier + ' 加上方向键，后两项按新修订交换一次，不派发消息',
      )
      check(
        lower,
        await a.key(1, modifier + '+' + down),
        modifier + ' 加下方向键，第二项后移一位且完整列表保存一次',
      )
    }
    if (!narrow) check('W15-180', await drag(a), '鼠标移动后仅在松开时保存排序，拖动预览和临时位置已撤下')
    else if (engine === 'chromium')
      check(
        'W15-181',
        await drag(a),
        'Chromium 触屏模拟长按至预览出现，移至第二项后松开，保存一次且预览已撤下',
      )
    await a.begin(draft)
    const preserved = async () => (await a.editor.inputValue()) === draft
    await device(async (b) => {
      const prior = state.items
      assert.ok(await b.key(2, up))
      check(
        'W15-200',
        (await a.save(() => a.activate(a.remove.first()), prior.slice(1), true)) && (await preserved()),
        '另一设备先改序，删除旧列表首项得到 409，单次 GET 采用新顺序，新增框未保存文字仍在，无重试',
      )
      assert.ok(await b.key(2, up))
      check(
        'W15-201',
        (await a.save(() => a.activate(a.clear), [], true)) && (await preserved()),
        '清空时检测到另一端更新，409 后只读回一次，保留整份现行非空数组和未存新增文字',
      )
      assert.ok(await b.key(2, up))
      check(
        'W15-202',
        (await a.key(0, down, true)) && (await preserved()),
        '排序时遇到另一端不同顺序，409 后仅 GET 一次，显示最新数组与核对提示，不重放旧写入',
      )
    })
    const focused = async () =>
      (await preserved()) && (await a.editor.evaluate((el) => document.activeElement === el))
    check(
      'W15-198',
      (await a.save(() => a.activate(a.remove.first()), state.items.slice(1))) && (await focused()),
      '新增框打开时只移除原列表第一项，提交未带草稿并恢复焦点',
    )
    check(
      'W15-199',
      (await a.save(() => a.activate(a.clear), [])) && (await focused()),
      '新增框打开时保存空列表，不提交草稿，文字和焦点保持',
    )
  }),
)
