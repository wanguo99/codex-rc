import { test, assert, button, field, active, component } from './harness.mjs'
import { workbench, phone, tick, gone } from './workbench.mjs'

const dialog = (p) => p.getByRole('dialog', { name: '常用提示词', exact: true })
const trigger = (p) => button(p, '常用提示词')
const promptControls = (p) => {
  const panel = dialog(p)
  return {
    panel,
    editor: field(panel, '新的常用提示词'),
    add: button(panel, /添加常用提示词/),
    save: button(panel, '添加'),
    close: button(panel, '关闭常用提示词'),
    choices: panel.locator('.template-choice'),
    clear: button(panel, '清空常用提示词'),
  }
}
const putPrompt = (r) => r.url().endsWith('/prompts') && r.request().method() === 'PUT'

test('prompt manager works without selection, in a cold thread and in the archive', () =>
  workbench(
    async ({ page: p, input, open, statusFilter, commandWrites }) => {
      const { panel, choices, close } = promptControls(p)
      for (const where of ['empty', 'cold', 'archive']) {
        if (where === 'cold') {
          await button(p, '加载更多会话 · west').click()
          await open('历史项目')
        }
        if (where === 'archive') {
          await statusFilter.selectOption('archived')
          await open('归档合成项目')
        }
        await trigger(p).click()
        await panel.getByText(/管理常用提示词 · 账号同步/).waitFor()
        const option = choices.first()
        await option.waitFor()
        // CHECK prompts-only
        assert.equal(await input.count(), 0)
        assert.equal(await option.getAttribute('aria-disabled'), 'true')
        await option.evaluate((el) => el.click())
        assert.ok(await panel.isVisible())
        assert.equal(await button(p, '粘贴文字、图片或文件').count(), 0)
        await close.click()
        await active(trigger(p))
      }
      assert.equal(commandWrites.length, 0)
    },
    {},
    (ctx) =>
      ctx.created.push({ target: 'west', archived: true, thread: ctx.row('created-old', '归档合成项目') }),
  ))

test('prompt dialog closes by keyboard, scrim or title, restores focus and removes unfinished text', () =>
  workbench(async ({ page: p, open, input, commandWrites }) => {
    await open()
    const { panel, choices, close, editor, add } = promptControls(p)
    for (const method of ['Escape', 'scrim', 'close']) {
      await trigger(p).click()
      await choices.first().waitFor()
      // CHECK prompts-focus
      await active(choices.first())
      assert.equal(await trigger(p).getAttribute('aria-expanded'), 'true')
      await add.click()
      await active(editor)
      assert.equal(await editor.inputValue(), '')
      await editor.fill('未保存内容')
      if (method === 'Escape') await editor.press('Escape')
      if (method === 'scrim') await p.mouse.click(2, 2)
      if (method === 'close') await close.click()
      await gone(panel)
      // CHECK prompts-dismiss
      await active(trigger(p))
      assert.equal(await trigger(p).getAttribute('aria-expanded'), 'false')
      assert.equal(await input.inputValue(), '')
    }
    assert.equal(commandWrites.length, 0)
  }))

test('prompt form prefill, cancellation, duplicate, composition lock, submit and clear', () =>
  workbench(async ({ page: p, open, input, promptLibraries, commandWrites }) => {
    const { panel, add, editor, save, choices, clear } = promptControls(p)
    await open()
    await input.fill('  账号收藏　')
    await trigger(p).click()
    await add.click()
    // CHECK prompts-prefill
    assert.equal(await editor.inputValue(), '账号收藏')
    await button(panel, '取消').click()
    await active(add)
    await add.click()
    await save.click()
    await panel.getByText('该提示词已存在。').waitFor()
    // CHECK prompts-duplicate
    assert.equal(promptLibraries[0].revision, 0)
    await add.click()
    await editor.fill('\u001c　 ')
    assert.ok(await save.isDisabled())
    await editor.fill('正文')
    await editor.dispatchEvent('compositionstart')
    assert.ok(await save.isDisabled())
    await editor.evaluate((el) => el.form.requestSubmit())
    // CHECK prompts-ime
    await panel.getByText('常用提示词最多 20 条，每条 1–2000 字。').waitFor()
    await editor.dispatchEvent('compositionend')
    assert.ok(await save.isEnabled())
    await editor.press('Enter')
    await p.keyboard.insertText('补充')
    // CHECK prompts-newline
    assert.equal(await editor.inputValue(), '正文\n补充')
    await Promise.all([p.waitForResponse(putPrompt), save.click()])
    await panel.getByText('已添加。').waitFor()
    await active(add)
    assert.deepEqual(promptLibraries[0].items, ['账号收藏', '正文\n补充'])
    assert.equal(await input.inputValue(), '  账号收藏　')
    await Promise.all([p.waitForResponse(putPrompt), choices.first().press('ArrowDown')])
    // CHECK prompts-down
    assert.deepEqual(promptLibraries[0].items, ['正文\n补充', '账号收藏'])
    await p.locator('.template-remove:enabled').first().waitFor()
    await choices.first().press('ArrowUp')
    await choices.last().press('ArrowDown')
    await tick(p)
    // CHECK prompts-bounds
    assert.equal(promptLibraries[0].revision, 2)
    await Promise.all([p.waitForResponse(putPrompt), clear.click()])
    await panel.getByText(/暂无常用提示词/).waitFor()
    await active(add)
    // CHECK prompts-clear
    assert.deepEqual(promptLibraries[0].items, [])
    assert.equal(await clear.count(), 0)
    assert.equal(commandWrites.length, 0)
  }))

test('long current draft is not silently truncated to make a prompt and an empty library focuses Add', () =>
  workbench(
    async ({ page: p, input, open }) => {
      await open()
      await input.fill('长'.repeat(2001))
      const { add, editor, panel, save } = promptControls(p)
      await trigger(p).click()
      await active(add)
      await add.click()
      await panel.getByText('当前草稿超过 2000 字，请编辑常用提示词。').waitFor()
      // CHECK prompts-long
      assert.equal(await editor.inputValue(), '')
      assert.ok(await save.isDisabled())
      await editor.fill('😀'.repeat(2001))
      await panel.getByText(/2001 \/ 2000 .*超出 1 字/).waitFor()
      assert.ok(await save.isDisabled())
      assert.equal((await input.inputValue()).length, 2001)
    },
    {},
    (ctx) => (ctx.promptLibraries[0].items = []),
  ))

test('twentieth prompt blocks new additions until one is removed', () =>
  workbench(
    async ({ page: p, promptLibraries }) => {
      const { add, panel, choices } = promptControls(p)
      await trigger(p).click()
      await choices.nth(19).waitFor()
      // CHECK prompts-twenty
      assert.ok(await add.isDisabled())
      await button(panel, '移除常用提示词').nth(8).click()
      await p.locator('.template-add:enabled').waitFor()
      assert.ok(await add.isEnabled())
      assert.equal(promptLibraries[0].items.length, 19)
      assert.ok(!promptLibraries[0].items.includes('第8项'))
    },
    {},
    (ctx) => (ctx.promptLibraries[0].items = Array.from({ length: 20 }, (_, n) => '第' + n + '项')),
  ))

test('first load pending, repeated open coalesces, invalid payload then manual reload', async () => {
  let allowed = false,
    started = 0,
    release
  const pending = new Promise((resolve) => (release = resolve))
  await workbench(
    async ({ page: p }) => {
      const { add, choices, panel, close } = promptControls(p)
      const before = started
      assert.ok(before > 0)
      try {
        await trigger(p).click()
        await panel.getByText('正在读取提示词…').waitFor()
        // CHECK prompts-first
        assert.ok(await add.isDisabled())
        await active(close)
        assert.equal(started, before)
      } finally {
        release()
      }
      await panel.getByText(/提示词暂不可用/).waitFor()
      assert.ok(await add.isDisabled())
      allowed = true
      await button(panel, '重新读取').click()
      await choices.first().waitFor()
      // CHECK prompts-reload
      assert.equal(await choices.first().innerText(), '有效内容')
      assert.equal(started, before + 1)
    },
    {},
    async ({ page: p }) => {
      await p.route('**/api/v2/prompts', async (route) => {
        started++
        await pending
        return route.fulfill({
          json: allowed ? { revision: 1, items: ['有效内容'] } : { revision: -1, items: [7] },
        })
      })
    },
  )
})

test('lost prompt write and conflicting prompt change reconcile from a fresh GET without another PUT', () =>
  workbench(async ({ page: p, promptLibraries }) => {
    const { add, save, editor, panel, choices, clear } = promptControls(p)
    await trigger(p).click()
    await choices.first().waitFor()
    const state = promptLibraries[0]
    const calls = []
    let mode = 'lost',
      release
    const pending = new Promise((resolve) => (release = resolve))
    await p.route('**/api/v2/prompts', async (route) => {
      const req = route.request()
      calls.push(req.method())
      if (req.method() === 'GET') {
        if (mode === 'lost') await pending
        return route.fulfill({ json: state })
      }
      const update = req.postDataJSON()
      assert.equal(update.revision, state.revision)
      state.revision++
      if (mode === 'lost') {
        state.items = update.items
        return route.abort()
      }
      state.items = ['新设备内容']
      return route.fulfill({ status: 409, json: { detail: '更新冲突' } })
    })
    try {
      await add.click()
      await editor.fill('新增')
      await save.click()
      await panel.getByText(/保存结果待核对/).waitFor()
      // CHECK prompts-unknown
      assert.ok((await save.isDisabled()) && (await clear.isDisabled()))
    } finally {
      release()
    }
    await panel.getByText('已添加。').waitFor()
    // CHECK prompts-recovered
    assert.deepEqual(await choices.allTextContents(), ['账号收藏', '新增'])
    assert.deepEqual(calls, ['PUT', 'GET'])
    mode = 'conflict'
    await add.click()
    await editor.fill('保留本地输入')
    await save.click()
    await panel.getByText(/提示词已更新，请核对列表后重新保存/).waitFor()
    // CHECK prompts-conflict
    assert.deepEqual(await choices.allTextContents(), ['新设备内容'])
    assert.equal(await editor.inputValue(), '保留本地输入')
    assert.ok(await save.isEnabled())
    assert.deepEqual(calls, ['PUT', 'GET', 'PUT', 'GET'])
  }))

test('template component fallback is local, and invalid or disabled items cannot send', async (t) => {
  const p = await component(t)
  await p.evaluate(async () =>
    window.mount(
      'ComposerInput.vue',
      {
        templates: ['  ', '合成'],
        modelValue: '',
        disabled: false,
        canSendTemplate: true,
        inputHistory: [],
        placeholder: '输入',
        'onUpdate:templates': (items) => (window.props.templates = items),
      },
      {},
      ['sendTemplate'],
    ),
  )
  const { panel, add, editor, save, choices } = promptControls(p)
  await trigger(p).click()
  await panel.getByText(/仅本次登录保留/).waitFor()
  await choices.first().click()
  // CHECK prompts-invalid
  await panel.getByText('请输入非空内容。').waitFor()
  await add.click()
  await editor.fill('本地新增')
  await save.click()
  // CHECK prompts-temp
  assert.deepEqual(await p.evaluate(() => window.props.templates), ['  ', '合成', '本地新增'])
  await p.evaluate(() => (window.props.canSendTemplate = false))
  await choices.last().evaluate((el) => el.click())
  assert.deepEqual(await p.evaluate(() => window.calls), [])
  await p.evaluate(() => (window.props.canSendTemplate = true))
  await choices.last().click()
  assert.deepEqual(await p.evaluate(() => window.calls), [['sendTemplate', '本地新增']])
})

test('prompt revisions refresh after online or verified reconnect and expire with the account', async (t) => {
  const p = await component(t)
  const network = []
  let mode = 'initial',
    release
  const pending = new Promise((resolve) => (release = resolve))
  await p.route('**/api/v2/prompts', async (route) => {
    const req = route.request()
    network.push(req.method())
    const items = [mode]
    if (req.method() === 'PUT') {
      await pending
      return route.fulfill({ json: { revision: 2, items: req.postDataJSON().items } })
    }
    if (mode === 'invalid') return route.fulfill({ json: { revision: 1, items: [4] } })
    return route.fulfill({ json: { revision: 1, items } })
  })
  await p.evaluate(async () => {
    const { usePromptLibrary } = await import('/src/promptLibrary.ts')
    const { bindSessionDevice, bindMutationReadiness } = await import('/src/api.ts')
    bindSessionDevice('fixture')
    bindMutationReadiness(() => true)
    window.account = Vue.ref('scope-a')
    window.app = Vue.createApp({
      setup() {
        window.library = usePromptLibrary('/api/v2/prompts', window.account)
        return () => Vue.h('div', window.library.items.value.join(','))
      },
    })
    window.app.mount('#app')
  })
  const data = () =>
    p.evaluate(() => [window.library.items.value, window.library.ready.value, window.library.busy.value])
  await p.getByText('initial').waitFor()
  for (const ev of ['online', 'codex-rc:read-connection-restored']) {
    mode = ev
    await p.evaluate((ev) => window.dispatchEvent(new Event(ev)), ev)
    await p.getByText(ev, { exact: true }).waitFor()
    // CHECK prompts-online
    assert.deepEqual(await data(), [[ev], true, false])
  }
  mode = 'invalid'
  await p.evaluate(() => window.library.refresh())
  // CHECK prompts-invalid-read
  assert.deepEqual(await data(), [['codex-rc:read-connection-restored'], false, false])
  assert.equal(await p.evaluate(() => window.library.save(['拒绝'])), false)
  mode = 'fresh'
  await p.evaluate(() => window.library.refresh())
  const written = p.waitForRequest((r) => r.url().endsWith('/prompts') && r.method() === 'PUT')
  await p.evaluate(() => {
    window.inflight = window.library.save(['旧设备内容'])
  })
  await written
  try {
    await p.evaluate(() => window.library.refresh())
    // CHECK prompts-busy
    assert.equal(await p.evaluate(() => window.library.save(['并发内容'])), false)
    await p.evaluate(() => (window.account.value = null))
    assert.deepEqual(await data(), [[], false, false])
    mode = 'new'
    await p.evaluate(() => (window.account.value = 'scope-b'))
    await p.getByText('new', { exact: true }).waitFor()
  } finally {
    release()
  }
  // CHECK prompts-late
  assert.equal(await p.evaluate(() => window.inflight), false)
  assert.deepEqual(await data(), [['new'], true, false])
  await p.evaluate(() => {
    window.app.unmount()
    window.dispatchEvent(new Event('online'))
    window.dispatchEvent(new Event('codex-rc:read-connection-restored'))
  })
  await tick(p)
  // CHECK prompts-cleanup
  assert.deepEqual(await data(), [[], false, false])
  assert.deepEqual(network, ['GET', 'GET', 'GET', 'GET', 'GET', 'PUT', 'GET'])
})

test('touch press, scroll, pointer cancellation and prompt reorder never send a template', () =>
  workbench(
    async ({ page: p, promptLibraries, commandWrites, open }) => {
      await open()
      await trigger(p).tap()
      const { choices } = promptControls(p)
      await choices.first().waitFor()
      const list = p.locator('.template-list')
      const ghost = p.locator('.drag-preview')
      await choices.first().evaluate((el) => {
        el.setPointerCapture = () => {}
        el.hasPointerCapture = () => true
        window.drag = (kind, end = false) => {
          const first = el.getBoundingClientRect()
          const list = el.closest('.template-list').getBoundingClientRect()
          const event = new PointerEvent(kind, {
            isPrimary: true,
            pointerId: 43,
            button: 0,
            pointerType: 'touch',
            bubbles: true,
            cancelable: true,
            clientX: first.x + 10,
            clientY: end ? list.bottom - 3 : first.y + 5,
          })
          return el.dispatchEvent(event)
        }
      })
      const emit = (kind, end = false) => p.evaluate(([kind, end]) => window.drag(kind, end), [kind, end])
      await emit('pointerdown')
      await emit('pointermove', true)
      await emit('pointerup', true)
      // CHECK prompts-short-swipe
      assert.equal(await ghost.count(), 0)
      for (const reason of ['pointercancel', 'lostpointercapture', 'blur', 'pointerup']) {
        await list.evaluate((el) => (el.scrollTop = 0))
        await emit('pointerdown')
        await ghost.waitFor()
        const blocked = await choices.first().evaluate((el) =>
          ['touchmove', 'contextmenu'].map((name) => {
            const e = new Event(name, { bubbles: true, cancelable: true })
            return !el.dispatchEvent(e)
          }),
        )
        // CHECK prompts-touch-hold
        assert.deepEqual(blocked, [true, true])
        await emit('pointermove', true)
        // CHECK prompts-edge
        assert.ok(await list.evaluate((el) => el.scrollTop > 0))
        const save = reason === 'pointerup' ? p.waitForResponse(putPrompt) : null
        if (reason === 'blur') await p.evaluate(() => window.dispatchEvent(new Event('blur')))
        else await emit(reason, true)
        await gone(ghost)
        if (save) await save
        // CHECK prompts-touch-commit
        assert.equal(promptLibraries[0].revision, reason === 'pointerup' ? 1 : 0)
      }
      assert.notEqual(promptLibraries[0].items[0], '项目0')
      assert.equal(commandWrites.length, 0)
    },
    phone,
    (ctx) => (ctx.promptLibraries[0].items = Array.from({ length: 20 }, (_, i) => '项目' + i)),
  ))

test('selecting a prompt on a phone sends only the prompt', () =>
  workbench(async ({ page: p, input, open, commandWrites }) => {
    await open()
    await input.fill('保留草稿')
    await p.locator('button.send:enabled').waitFor()
    await trigger(p).tap()
    const { choices, panel } = promptControls(p)
    const sent = p.waitForResponse((r) => r.url().endsWith('/messages') && r.ok())
    await choices.first().tap()
    await sent
    await gone(panel)
    // CHECK prompts-tap-send
    assert.equal(commandWrites.at(-1).body.text, '账号收藏')
    assert.equal(await input.inputValue(), '保留草稿')
  }, phone))

test('plan release uses prompt management without a message textarea', () =>
  workbench(
    async ({ page: p, input, open, commandWrites }) => {
      await open()
      await p.getByText('等待卸载', { exact: true }).first().waitFor()
      await trigger(p).click()
      const { panel, choices } = promptControls(p)
      await panel.getByText(/管理常用提示词/).waitFor()
      // CHECK prompts-plan
      assert.equal(await input.count(), 0)
      assert.equal(await choices.first().getAttribute('aria-disabled'), 'true')
      assert.equal(commandWrites.length, 0)
    },
    {},
    (ctx) => {
      ctx.a.planReleasePending = true
      ctx.a.canSend = false
    },
  ))

test('an account refresh during drag retires the old slot without submitting', () =>
  workbench(
    async ({ page: p, promptLibraries, commandWrites, open }) => {
      await open()
      await trigger(p).click()
      const { choices } = promptControls(p)
      const first = await choices.first().boundingBox()
      const end = await choices.last().boundingBox()
      await p.mouse.move(first.x + 10, first.y + 10)
      await p.mouse.down()
      await p.mouse.move(end.x + 10, end.y + 10, { steps: 5 })
      await p.locator('.drag-preview').waitFor()
      promptLibraries[0].items = ['甲', '乙', '新内容']
      await p.evaluate(() => window.dispatchEvent(new Event('online')))
      await dialog(p).getByText('新内容').waitFor()
      await p.mouse.up()
      await gone(p.locator('.drag-preview'))
      await tick(p)
      // CHECK prompts-drag-replaced
      assert.deepEqual(promptLibraries[0], { revision: 0, items: ['甲', '乙', '新内容'] })
      assert.equal(commandWrites.length, 0)
    },
    {},
    (ctx) => (ctx.promptLibraries[0].items = ['甲', '乙', '丙']),
  ))

for (const key of ['Enter', 'Space']) {
  test('keyboard activation sends a prompt with ' + key + ' while retaining draft files', () =>
    workbench(async ({ page: p, open, input, commandWrites }) => {
      await open()
      await p.locator('.attach-button:enabled').waitFor()
      await input.fill('未发送')
      const chooser = p.waitForEvent('filechooser')
      await p.locator('.attach-button').click()
      await (
        await chooser
      ).setFiles({ name: 'fixture.txt', mimeType: 'text/plain', buffer: Buffer.from('模拟文本') })
      const file = p.locator('.composer .attached-file')
      await file.waitFor()
      const { panel, choices } = promptControls(p)
      await trigger(p).click()
      const option = choices.first()
      const expected = (await option.textContent()).trim()
      await active(option)
      await Promise.all([p.waitForResponse('**/east/threads/shared/messages'), option.press(key)])
      await gone(panel)
      // CHECK prompts-keyboard
      assert.equal(commandWrites[0].body.text, expected)
      assert.equal(commandWrites[0].body.files, undefined)
      assert.equal(await input.inputValue(), '未发送')
      assert.ok(await file.isVisible())
    }),
  )
}

test('a failed prompt refresh locks edits but a previously displayed choice remains usable', () =>
  workbench(async ({ page: p, open, input, commandWrites }) => {
    await open()
    await p.locator('.attach-button:enabled').waitFor()
    const { panel, add, choices, clear, close } = promptControls(p)
    await trigger(p).click()
    await choices.first().waitFor()
    await close.click()
    await tick(p)
    await p.route('**/api/v2/prompts', (r) => r.fulfill({ json: { revision: -1, items: [] } }))
    await trigger(p).click()
    await panel.getByText(/提示词暂不可用/).waitFor()
    assert.ok(await add.isDisabled())
    assert.ok(await clear.isDisabled())
    const expected = (await choices.first().textContent()).trim()
    await Promise.all([p.waitForResponse('**/east/threads/shared/messages'), choices.first().click()])
    // CHECK prompts-stale-send
    assert.equal(commandWrites[0].body.text, expected)
    assert.equal(await input.inputValue(), '')
  }))

test('a drag toward the start scrolls up, cancelled drag and crossing the scrim do not commit', () =>
  workbench(
    async ({ page: p, promptLibraries, commandWrites, open }) => {
      await open()
      await trigger(p).click()
      const { panel, choices } = promptControls(p)
      await choices.first().waitFor()
      await p.emulateMedia({ reducedMotion: 'reduce' })
      await tick(p)
      const list = panel.locator('.template-list')
      await list.evaluate((el) => (el.scrollTop = el.scrollHeight))
      const before = await list.evaluate((el) => el.scrollTop)
      assert.ok(before > 0)
      const last = await choices.last().boundingBox()
      await p.mouse.move(last.x + 12, last.y + 6)
      await p.mouse.down()
      await p.mouse.move(last.x + 12, last.y - 55, { steps: 4 })
      const ghost = p.locator('.drag-preview')
      await ghost.waitFor()
      const frame = await list.boundingBox()
      const start = await list.evaluate((el) => el.scrollTop)
      await p.mouse.move(frame.x + 20, frame.y + 12)
      for (let x = 22; x < 48; x += 6) await p.mouse.move(frame.x + x, frame.y + 9)
      // CHECK prompts-up-edge
      assert.ok((await list.evaluate((el) => el.scrollTop)) < start)
      // CHECK prompts-reduced
      assert.equal(
        await list.evaluate(
          (el) => [...el.querySelectorAll('.template-option')].flatMap((row) => row.getAnimations()).length,
        ),
        0,
      )
      await p.keyboard.press('Escape')
      await p.mouse.up()
      await gone(ghost)
      if (!(await panel.isVisible())) await trigger(p).click()
      const header = await panel.locator('h2').boundingBox()
      await p.mouse.move(header.x + 5, header.y + 5)
      await p.mouse.down()
      await p.mouse.move(3, 3)
      await p.mouse.up()
      // CHECK prompts-cross
      assert.ok(await panel.isVisible())
      assert.equal(promptLibraries[0].revision, 0)
      assert.equal(commandWrites.length, 0)
    },
    { viewport: { width: 470, height: 520 } },
    (ctx) => (ctx.promptLibraries[0].items = Array.from({ length: 20 }, (_, i) => '项目' + i)),
  ))

test('the prompt textarea resizes vertically within the dialog and a denied read can be retried', () =>
  workbench(async ({ page: p, open, commandWrites }) => {
    await open()
    const { panel, choices, editor, add } = promptControls(p)
    await trigger(p).click()
    await choices.first().waitFor()
    await add.click()
    await editor.fill('可按需扩展')
    const initial = await editor.boundingBox()
    const geometry = () =>
      editor.evaluate((el) => {
        const style = getComputedStyle(el)
        return [style.resize, el.offsetHeight, parseFloat(style.minHeight), parseFloat(style.maxHeight)]
      })
    const [resize, height, min, max] = await geometry()
    assert.equal(resize, 'vertical')
    await p.mouse.move(initial.x + initial.width - 5, initial.y + initial.height - 5)
    await p.mouse.down()
    await p.mouse.move(initial.x + initial.width + 30, initial.y + initial.height + 140, { steps: 7 })
    await p.mouse.up()
    await tick(p)
    const [, actual] = await geometry()
    // CHECK prompts-resize
    assert.ok(actual > height && actual >= min && actual <= max)
    assert.equal(await editor.inputValue(), '可按需扩展')
    const before = await editor.boundingBox()
    assert.ok(Math.abs(before.width - initial.width) < 1)
    await p.route(
      '**/api/v2/prompts',
      (route) => route.fulfill({ status: 400, json: { detail: '隔离读取失败' } }),
      { times: 1 },
    )
    await p.evaluate(() => window.dispatchEvent(new Event('online')))
    await panel.getByText(/提示词暂不可用/).waitFor()
    // CHECK prompts-read-denied
    assert.ok(await button(panel, '添加').isDisabled())
    await button(panel, '重新读取').click()
    await panel.locator('.template-add-form button.primary:enabled').waitFor()
    assert.equal(await editor.inputValue(), '可按需扩展')
    assert.equal(commandWrites.length, 0)
  }))
