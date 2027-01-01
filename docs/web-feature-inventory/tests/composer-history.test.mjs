import { test, assert, component, active, button, field } from './harness.mjs'
import { workbench, phone, gone, tick } from './workbench.mjs'

test('history source filters, newest pure text first, pagination budget and abort', async (t) => {
  const p = await component(t)
  const results = await p.evaluate(async () => {
    const { recentInputs, mergeInputHistory, extendInputs } = await import('/src/composerHistory.ts')
    const user = (text, mix = {}) => ({ text, type: 'userMessage', ...mix })
    const items = [
      user(' 旧 '),
      user(' '),
      user('重复'),
      user('新'),
      user('  重复  '),
      user('已截断', { truncatedText: true }),
      user('模型回复', { type: 'agentMessage' }),
      ...['image', 'localImage', 'skill', 'mention', '附件'].map((tag) => user('说明\n[' + tag + ']\n正文')),
      user('保留内联 [image] 标记'),
      user('长'.repeat(64001)),
    ]
    const filtered = recentInputs([{ items }], [' 新 ', '确认的本地文本', '确认的本地文本'])
    const limited = mergeInputHistory(
      ['前置', '前置'],
      Array.from({ length: 20 }, (_, i) => String(i)),
    )
    const counts = []
    for (const mode of ['max', 'cycle', 'abort', 'full']) {
      let reads = 0
      const ctl = new AbortController()
      const result = await extendInputs(
        mode === 'full' ? limited : ['首先'],
        'next',
        async () => {
          reads++
          if (mode === 'abort') ctl.abort()
          return {
            turns: [{ items: [user('新' + reads), user('首先')] }],
            nextCursor: mode === 'cycle' ? 'next' : 'after' + reads,
          }
        },
        ctl.signal,
      )
      counts.push([reads, result.length])
    }
    return { filtered, limited, counts }
  })
  // CHECK history-source
  assert.deepEqual(results.filtered, ['确认的本地文本', '新', '保留内联 [image] 标记', '重复', '旧'])
  // CHECK history-ten
  assert.deepEqual(results.limited, ['前置', '0', '1', '2', '3', '4', '5', '6', '7', '8'])
  // CHECK history-budget
  assert.deepEqual(results.counts, [
    [4, 5],
    [1, 2],
    [1, 1],
    [0, 10],
  ])
})

test('older input search uses transcript cursors, without adding items or moving the reader', () =>
  workbench(async ({ page: p, input, open, chat, versions, commandWrites }) => {
    const cursors = []
    await p.route('**/east/threads/shared/transcript?*', (r) => {
      const cursor = new URL(r.request().url()).searchParams.get('cursor')
      if (!cursor) return r.fallback()
      cursors.push(cursor)
      return r.fulfill({
        json: {
          turns: [
            {
              id: 'older-' + cursor,
              status: 'completed',
              items: [
                {
                  type: 'userMessage',
                  text: cursor === 'older-messages' ? '第一段合成内容' : '第二段合成内容',
                  id: 'i-' + cursor,
                },
              ],
            },
          ],
          nextCursor: cursor === 'older-messages' ? 'second' : null,
          targetId: 'east',
          epoch: versions.east.epoch,
          threadId: 'shared',
        },
      })
    })
    await open()
    await p.getByText('项目 A 最近消息', { exact: true }).waitFor()
    await input.fill('原内容')
    await input.press('ArrowUp')
    assert.equal(await input.inputValue(), '历史输入 A')
    assert.deepEqual(cursors, [])
    await tick(p)
    const at = await chat.evaluate((el) => el.scrollTop)
    await input.press('ArrowUp')
    await p.getByText('历史 2/3', { exact: true }).waitFor()
    // CHECK history-real
    assert.deepEqual(cursors, ['older-messages', 'second'])
    assert.equal(await input.inputValue(), '第一段合成内容')
    assert.equal(await chat.getByText('第一段合成内容').count(), 0)
    assert.ok(Math.abs((await chat.evaluate((el) => el.scrollTop)) - at) < 2)
    await input.press('ArrowUp')
    assert.equal(await input.inputValue(), '第二段合成内容')
    await input.press('ArrowUp')
    assert.deepEqual(cursors, ['older-messages', 'second'])
    await input.press('ArrowDown')
    // CHECK history-newer
    assert.equal(await input.inputValue(), '第一段合成内容')
    await input.press('Escape')
    assert.equal(await input.inputValue(), '原内容')
    assert.equal(commandWrites.length, 0)
  }))

async function recall(t, options = {}, initial = ['一', '二']) {
  const p = await component(t, options)
  await p.evaluate(async (initial) => {
    document.getElementById('app').classList.add('composer')
    window.reads = []
    await window.mount('ComposerInput.vue', {
      modelValue: '',
      templates: [],
      inputHistory: initial,
      placeholder: '输入',
      disabled: false,
      canSendTemplate: false,
      'onUpdate:modelValue': (v) => (window.props.modelValue = v),
      hasOlderInputs: true,
      loadInputHistory: (list, signal) =>
        new Promise((resolve, reject) => window.reads.push({ list, signal, resolve, reject })),
    })
  }, initial)
  return {
    p,
    input: field(p, '会话消息输入'),
    prev: button(p, '上一条历史输入'),
    next: button(p, '下一条历史输入'),
  }
}

test('touch recall and keyboard arrows share the snapshot, cursor, selection and cancellation', async (t) => {
  const { p, input, prev, next } = await recall(t, phone)
  await input.fill('带选区\n的草稿')
  await input.evaluate((el) => el.setSelectionRange(1, 4, 'backward'))
  assert.ok(await next.isDisabled())
  await prev.tap()
  await active(input)
  // CHECK history-touch
  assert.equal(await input.inputValue(), '一')
  assert.equal(await input.evaluate((el) => el.selectionStart), 1)
  await p.evaluate(() => (window.props.inputHistory = ['新收到的输入']))
  await input.press('ArrowUp')
  // CHECK history-snapshot
  assert.equal(await input.inputValue(), '二')
  await p.getByText('历史 2/2').waitFor({ state: 'attached' })
  // CHECK history-narrow
  assert.equal(await p.getByText('历史 2/2').isVisible(), false)
  await next.tap()
  assert.equal(await input.inputValue(), '一')
  await input.press('ArrowDown')
  // CHECK history-restore
  assert.deepEqual(
    await input.evaluate((el) => [el.value, el.selectionStart, el.selectionEnd, el.selectionDirection]),
    ['带选区\n的草稿', 1, 4, 'backward'],
  )
  await prev.tap()
  assert.equal(await input.inputValue(), '新收到的输入')
  await next.tap()
  assert.equal(await input.inputValue(), '带选区\n的草稿')
  await p.setViewportSize({ width: 810, height: 380 })
  // CHECK history-touch-wide
  assert.ok(await prev.isVisible())
})

test('older input errors retry by request, stop at exhausted page and edit abandons recall', async (t) => {
  const { p, input, prev, next } = await recall(t, phone, ['一'])
  await input.fill('原稿')
  await prev.tap()
  await prev.tap()
  await p.getByText('正在读取历史输入…').waitFor()
  assert.ok(await prev.isDisabled())
  await input.press('ArrowUp')
  // CHECK history-pending
  assert.equal(await p.evaluate(() => window.reads.length), 1)
  await p.evaluate(() => window.reads[0].reject(new Error('fixture read error')))
  await p.getByText('历史输入读取失败，可再次尝试').waitFor()
  // CHECK history-failure
  assert.ok(await prev.isEnabled())
  await prev.tap()
  await p.evaluate(() => window.reads[1].resolve(['一']))
  await p.getByText('没有更早的可用输入').waitFor()
  // CHECK history-exhaust
  assert.ok(await prev.isDisabled())
  await next.tap()
  assert.equal(await input.inputValue(), '原稿')
  await prev.tap()
  await input.fill('修改后')
  await input.press('Escape')
  // CHECK history-edit
  assert.equal(await input.inputValue(), '修改后')
  assert.ok(await next.isDisabled())
})

test('pending history cancellation on keyboard, button, external edit, disabling and unmount', async (t) => {
  const { p, input, prev, next } = await recall(t, phone, [])
  await input.fill('起点')
  for (const reason of ['Escape', 'ArrowDown', 'touch', 'edit', 'external', 'disabled', 'unmount']) {
    await prev.tap()
    await p.getByText('正在读取历史输入…').waitFor()
    if (reason === 'touch') await next.tap()
    else if (reason === 'edit') await input.fill('编辑中')
    else if (reason === 'external') await p.evaluate(() => (window.props.modelValue = '外部替换'))
    else if (reason === 'disabled') await p.evaluate(() => (window.props.disabled = true))
    else if (reason === 'unmount') await p.evaluate(() => window.mountedApp.unmount())
    else await input.press(reason)
    // CHECK history-cancel
    assert.ok(await p.evaluate(() => window.reads.at(-1).signal.aborted), reason)
    await p.evaluate(() => window.reads.at(-1).resolve(['过期输入']))
    await gone(p.getByText('正在读取历史输入…'))
    if (reason !== 'unmount') {
      const expected = reason === 'edit' ? '编辑中' : reason === 'external' ? '外部替换' : '起点'
      assert.equal(await input.inputValue(), expected)
      assert.ok(await next.isDisabled())
      await p.evaluate(() => (window.props.disabled = false))
      await input.fill('起点')
    }
  }
})

test('first older input with no local history and the ten-input hard stop', async (t) => {
  const { p, input, prev, next } = await recall(t, { viewport: { width: 760, height: 820 } }, [])
  await prev.click()
  await p.evaluate(() => window.reads[0].resolve(Array.from({ length: 12 }, (_, i) => String(i))))
  await p.getByText('历史 1/10').waitFor()
  // CHECK history-empty-page
  assert.equal(await input.inputValue(), '0')
  for (let n = 1; n < 10; n++) await input.press('ArrowUp')
  assert.equal(await input.inputValue(), '9')
  assert.ok(await prev.isDisabled())
  await input.press('ArrowUp')
  assert.equal(await p.evaluate(() => window.reads.length), 1)
  await input.press('Escape')
  await p.evaluate(() => (window.props.hasOlderInputs = false))
  assert.ok(await prev.isDisabled())
  assert.ok(await next.isDisabled())
  await p.setViewportSize({ width: 761, height: 820 })
  // CHECK history-width
  assert.equal(await prev.isVisible(), false)
})

test('draft slots retain local edits, isolate unbound accounts and block stale restoration', async (t) => {
  const p = await component(t)
  const result = await p.evaluate(async () => {
    const { useSessionDrafts } = await import('/src/workspace/draftsStore.ts')
    const effects = Vue.effectScope()
    let owner = null
    const drafts = effects.run(() => useSessionDrafts(() => owner))
    const ref = { target: 'a', epoch: 'epoch', threadId: 't' }
    const next = { ...ref, epoch: 'new' }
    const put = (value) => drafts.updateDraft('a', 'epoch', 't', value)
    const results = []
    put('草稿')
    owner = 'initial'
    drafts.observeAccount(ref, owner)
    drafts.prune({}, new Set(['a']))
    results.push(drafts.draft(ref))
    const snapshot = drafts.freeze(ref)
    results.push(drafts.draft(ref), snapshot.text)
    put('新内容')
    results.push(snapshot.restore(), drafts.draft(ref))
    drafts.prune({ a: { epoch: 'new', revision: 1 } }, new Set(['a']))
    results.push(drafts.recoverable(next))
    drafts.updateImages('a', 'new', 't', ['合成'])
    results.push(drafts.recoverable(next))
    drafts.removeAttachment(next, 0, true)
    drafts.updateFiles('a', 'new', 't', [{ name: 'f', content: 't' }])
    results.push(drafts.recoverable(next))
    drafts.removeAttachment(next, 0, false)
    drafts.updateDraft('a', 'new', 't', '另有草稿')
    results.push(drafts.recoverable(next))
    drafts.updateDraft('a', 'new', 't', '')
    drafts.recover(next, owner)
    results.push(drafts.draft(next), drafts.recoverable(next))
    const frozen = drafts.freeze(next)
    owner = 'different'
    results.push(frozen.restore())
    drafts.forgetTarget('a')
    effects.stop()
    results.push(drafts.hasDraft())
    return results
  })
  // CHECK history-freeze
  assert.deepEqual(result, [
    '草稿',
    '',
    '草稿',
    false,
    '新内容',
    true,
    false,
    false,
    false,
    '新内容',
    false,
    false,
    false,
  ])
})

test('an existing draft waits for a fresh control read, new text can be edited earlier', () =>
  workbench(async ({ page: p, input, open }) => {
    await open()
    await p.getByText('项目 A 最近消息', { exact: true }).waitFor()
    await input.fill('原设备草稿')
    await open('项目 B')
    await p.getByText('项目 B 最近消息', { exact: true }).waitFor()
    let release
    const pending = new Promise((resolve) => (release = resolve))
    await p.route('**/east/threads/shared/control*', async (r) => {
      await pending
      return r.fallback()
    })
    try {
      await open()
      await input.waitFor()
      // CHECK history-verified
      assert.equal(await input.inputValue(), '')
      assert.ok(await input.isDisabled())
    } finally {
      release()
    }
    await p.waitForFunction(() => document.querySelector('.composer-editor textarea')?.value === '原设备草稿')
    assert.ok(await input.isEnabled())
  }))

test('restoring a prior epoch requires another same-scope preference read and does not overwrite edits', () =>
  workbench(async ({ page: p, input, open, versions, publish, commandWrites }) => {
    await open()
    await p.getByText('项目 A 最近消息', { exact: true }).waitFor()
    await input.fill('跨连接文本')
    const changed = p.waitForResponse((r) => r.url().endsWith('/targets/east/preferences') && r.ok())
    versions.east = { epoch: 'renewed', revision: 1 }
    publish()
    await changed
    await open('项目 B')
    await open()
    const restore = button(p, '恢复上次草稿')
    await restore.waitFor()
    let mode = 'stale',
      release
    const pending = new Promise((resolve) => (release = resolve))
    await p.route('**/targets/east/preferences', async (route) => {
      if (mode === 'stale')
        return route.fulfill({ json: { targetId: 'east', epoch: 'old', data: {}, scope: null, revision: 0 } })
      if (mode === 'pause') await pending
      if (mode === 'error') return route.fulfill({ status: 400, json: { detail: '合成复查失败' } })
      return route.fallback()
    })
    await restore.click()
    await p.locator('.composer button:enabled').filter({ hasText: '恢复上次草稿' }).waitFor()
    // CHECK history-stale
    assert.equal(await input.inputValue(), '')
    mode = 'error'
    await restore.click()
    await p.getByText(/合成复查失败/).waitFor()
    mode = 'pause'
    try {
      await restore.click()
      // CHECK history-recheck
      assert.ok(await restore.isDisabled())
      await input.fill('本次编辑')
    } finally {
      release()
    }
    await gone(restore)
    await tick(p)
    assert.equal(await input.inputValue(), '本次编辑')
    mode = 'pass'
    await input.fill('')
    await restore.click()
    await gone(restore)
    // CHECK history-recover
    assert.equal(await input.inputValue(), '跨连接文本')
    assert.equal(commandWrites.length, 0)
  }))

test('device clear removes active and inactive drafts without posting', () =>
  workbench(async ({ page: p, input, open, commandWrites }) => {
    await open()
    await p.getByText('项目 A 最近消息', { exact: true }).waitFor()
    await input.fill('保留草稿 A')
    await open('项目 B')
    await p.getByText('项目 B 最近消息', { exact: true }).waitFor()
    await input.fill('保留草稿 B')
    await button(p, /用户账户菜单$/).click()
    await p.getByRole('menuitem', { name: '用户资料', exact: true }).click()
    const profile = p.getByRole('dialog', { name: '用户资料', exact: true })
    p.once('dialog', (d) => d.accept())
    await button(profile, '清除本设备界面数据').click()
    await profile.getByRole('status').waitFor()
    await button(profile, '关闭用户资料').click()
    for (const title of ['项目 A', '项目 B']) {
      await open(title)
      await p.getByText(title + ' 最近消息', { exact: true }).waitFor()
      // CHECK history-clear
      assert.equal(await input.inputValue(), '')
      assert.equal(await button(p, '恢复上次草稿').count(), 0)
    }
    assert.equal(commandWrites.length, 0)
  }))

test('a denied transcript prunes only the selected draft and does not recover it after access returns', () =>
  workbench(async ({ page: p, input, open, sessionRow, controls, commandWrites }) => {
    for (const title of ['项目 B', '项目 A']) {
      await open(title)
      await p.getByText(title + ' 最近消息', { exact: true }).waitFor()
      await input.fill(title + ' 草稿')
    }
    controls.denyTranscript = true
    await sessionRow('项目 B').locator('.thread-row').click()
    await p.getByText('你的远程工作台', { exact: true }).waitFor()
    controls.denyTranscript = false
    await open()
    await p.getByText('项目 A 最近消息', { exact: true }).waitFor()
    assert.equal(await input.inputValue(), '项目 A 草稿')
    await open('项目 B')
    await p.getByText('项目 B 最近消息', { exact: true }).waitFor()
    // CHECK history-denied
    assert.equal(await input.inputValue(), '')
    assert.equal(commandWrites.length, 0)
  }))

test('a blurred unsent draft postpones a new build reload until it is cleared', () =>
  workbench(async ({ page: p, input, open, controls, commandWrites }) => {
    await open()
    await p.getByText('项目 A 最近消息', { exact: true }).waitFor()
    await input.fill('不自动重载')
    await input.blur()
    const path = new URL(p.url())
    path.search = ''
    path.hash = ''
    await p.route(path.href, async (route) => {
      if (route.request().resourceType() !== 'fetch') return route.fallback()
      return route.fulfill({
        contentType: 'text/html',
        body: '<html data-codex-startup><script type="module" src="/assets/index-synthetic-next.js"></script></html>',
      })
    })
    const checked = p.waitForResponse((r) => r.url() === path.href && r.request().resourceType() === 'fetch')
    await controls.eventSocket.close({ code: 1001 })
    await checked
    // First poll runs at 2500 ms, then retries every 2000 ms.
    await p.waitForTimeout(2900)
    // CHECK history-asset
    assert.equal(await input.inputValue(), '不自动重载')
    const navigation = p.waitForEvent('framenavigated', { predicate: (f) => f === p.mainFrame() })
    await input.fill('')
    await input.blur()
    await navigation
    assert.equal(commandWrites.length, 0)
  }))
