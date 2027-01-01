import { assert, button, test, field, active } from './harness.mjs'
import { workbench, tick, phone, gone } from './workbench.mjs'

const settings = (run, options = {}, before) => {
  const personal = options.personal ?? { revision: 0, settings: null }
  return workbench(
    async (ctx) => {
      const { page: p } = ctx
      const dialog = p.getByRole('dialog', { name: '系统设置', exact: true })
      const tab = (name) => dialog.getByRole('tab', { name, exact: true })
      const choose = (name) => tab(name).click()
      const menu = button(p, '系统设置')
      const show = async () => {
        if (options.hasTouch) await button(p, '展开导航侧栏').tap()
        await menu.click()
        await dialog.waitFor()
        await tab('外观').waitFor()
      }
      const save = async () => {
        const response = p.waitForResponse(
          (r) => r.url().endsWith('/appearance') && r.request().method() === 'PUT',
        )
        await button(dialog, '保存设置').click()
        const saved = await response
        assert.equal(saved.status(), 200)
        await dialog.getByText('已保存', { exact: true }).waitFor()
        return saved.request().postDataJSON().settings
      }
      await run({ ...ctx, p, menu, dialog, tab, show, choose, save, personal })
    },
    { personal, ...options },
    before,
  )
}

for (const [name, options] of [
  ['桌面', {}],
  ['手机', phone],
]) {
  test(name + '系统设置的分类按键、完整六页签、弹层焦点和收起', () =>
    settings(
      async ({ p, menu, show, dialog, tab, choose }) => {
        await show()
        const names = ['外观', '交互', '终端', '状态', '通知', '更新']
        // CHECK sys-tabs
        assert.deepEqual(
          (await dialog.getByRole('tab').allTextContents()).map((t) => t.trim()),
          names,
        )
        assert.equal(await dialog.getAttribute('aria-modal'), options.hasTouch ? 'true' : null)
        for (const n of names) {
          if (options.hasTouch) await tab(n).tap()
          else await choose(n)
          // CHECK sys-switch-tab
          assert.ok(await dialog.getByRole('tabpanel', { name: n, exact: true }).isVisible())
          assert.equal(await tab(n).getAttribute('aria-selected'), 'true')
          assert.equal(await button(dialog, '保存设置').isVisible(), n !== '更新')
        }
        for (const [key, next] of [
          ['ArrowDown', '外观'],
          ['ArrowUp', '更新'],
          ['Home', '外观'],
          ['ArrowDown', '交互'],
          ['End', '更新'],
          ['ArrowRight', '更新'],
        ]) {
          const selected = dialog.getByRole('tab', { selected: true })
          await selected.press(key)
          // CHECK sys-tab-keys
          await active(tab(next))
        }
        if (options.hasTouch) {
          const close = button(dialog, '关闭设置')
          await close.press('Shift+Tab')
          // CHECK sys-focus
          assert.ok(
            await dialog.evaluate(
              (el) =>
                el.contains(document.activeElement) && el.querySelector('button') !== document.activeElement,
            ),
          )
          await p.keyboard.press('Tab')
          await active(close)
          await close.tap()
          await gone(dialog)
          await active(button(p, '展开导航侧栏'))
          await show()
        } else {
          assert.ok(await field(p, '界面模式').isDisabled())
          await menu.click()
          // CHECK sys-repeat
          await gone(dialog)
          await show()
          await p.locator('.workspace-panel-scrim').click({ position: { x: 2, y: 2 } })
          // CHECK sys-outside
          await gone(dialog)
          await show()
        }
        await tab('外观').press('Escape')
        // CHECK sys-escape
        await gone(dialog)
      },
      { ...options, terminal: true },
    ),
  )

  test(name + '侧栏快速切换界面模式、跟随系统、历史记录和外部链接', () =>
    workbench(async ({ page: p }) => {
      if (options.hasTouch) await button(p, '展开导航侧栏').tap()
      const rail = p.locator('.tool-rail')
      const picker = field(rail, '界面模式')
      const link = rail.getByRole('link', { name: 'GitHub 仓库（新标签页）' })
      // CHECK sys-rail-link
      assert.deepEqual(await link.evaluate((el) => [el.getAttribute('href'), el.target, el.rel]), [
        'https://github.com/wanguo99/codex-rc',
        '_blank',
        'noopener noreferrer',
      ])
      for (const theme of ['light', 'dark', 'system']) {
        const written = p.waitForResponse(
          (r) => r.url().endsWith('/appearance') && r.request().method() === 'PUT',
        )
        await picker.selectOption(theme)
        const data = (await written).request().postDataJSON()
        await p.waitForFunction((t) => history.state.codexRcThemePreference === t, theme)
        // CHECK sys-rail
        assert.equal(data.settings.theme, theme)
      }
      for (const mode of ['dark', 'light']) {
        await p.emulateMedia({ colorScheme: mode })
        await p.waitForFunction((mode) => document.documentElement.dataset.theme === mode, mode)
        // CHECK sys-follow
        assert.deepEqual(
          await p.evaluate(() => [
            document.querySelector('meta[name="color-scheme"]').content,
            history.state.codexRcThemePreference,
          ]),
          [mode, 'system'],
        )
      }
    }, options),
  )
}

test('数字与滑条有效边界、临时空值、失焦还原、丢弃和保存主题', () =>
  settings(async ({ p, dialog, save, personal, show, tab }) => {
    await show()
    const width = field(dialog, '正文宽度百分比')
    const range = field(dialog, '桌面正文宽度')
    const theme = field(dialog, '主题')
    assert.equal(await tab('终端').count(), 0)
    await width.fill('76')
    // CHECK sys-width
    assert.equal(await range.inputValue(), '76')
    for (const value of ['49', '101', '70.3', '']) {
      await width.fill(value)
      await width.blur()
      // CHECK sys-width-invalid
      assert.equal(await width.inputValue(), '76')
    }
    for (const [key, n] of [
      ['Home', '50'],
      ['ArrowRight', '51'],
      ['End', '100'],
      ['ArrowLeft', '99'],
    ]) {
      await range.press(key)
      // CHECK sys-width-range
      assert.equal(await width.inputValue(), n)
    }
    await theme.selectOption('light')
    await button(dialog, '关闭设置').click()
    await gone(dialog)
    assert.equal(personal.revision, 0)
    await show()
    // CHECK sys-discard
    assert.notEqual(await width.inputValue(), '99')
    for (const value of ['light', 'dark', 'system']) {
      await theme.selectOption(value)
      await width.fill('77')
      const body = await save()
      // CHECK sys-theme
      assert.deepEqual([body.theme, body.chatWidth], [value, 77])
      await p.waitForFunction((value) => history.state.codexRcThemePreference === value, value)
    }
  }))

const fields = [
  '模型',
  '推理强度',
  'Git 分支',
  '上下文',
  '账户额度',
  '连接状态',
  '权限',
  '重置时间',
  '重置倒计时',
]
test('逐个关闭、启用、上移、下移所有状态字段和起止边界', () =>
  settings(async ({ dialog, show, choose, save }) => {
    await show()
    await choose('状态')
    const order = () =>
      dialog
        .locator('.status-preference')
        .filter({ has: dialog.page().locator('input:checked') })
        .locator('label')
        .allTextContents()
        .then((v) => v.map((s) => s.trim()))
    assert.deepEqual(await order(), fields)
    for (const [index, label] of fields.entries()) {
      const start = await order()
      const up = button(dialog, '上移' + label)
      const down = button(dialog, '下移' + label)
      for (const [control, delta] of index === 0
        ? [
            [up, 0],
            [down, 1],
            [up, -1],
          ]
        : index === 8
          ? [
              [down, 0],
              [up, -1],
              [down, 1],
            ]
          : [
              [up, -1],
              [down, 1],
            ]) {
        const position = (await order()).indexOf(label)
        await control.click()
        // CHECK sys-fields-move
        assert.equal((await order()).indexOf(label), position + delta)
      }
      assert.deepEqual(await order(), start)
    }
    for (const label of fields) {
      await field(dialog, label).uncheck()
      // CHECK sys-fields-disable
      assert.equal(
        (await button(dialog, '上移' + label).count()) + (await button(dialog, '下移' + label).count()),
        0,
      )
    }
    assert.deepEqual((await save()).statusFields, [])
    for (const label of fields.toReversed()) {
      await field(dialog, label).check()
      // CHECK sys-fields-enable
      assert.equal((await order()).at(-1), label)
    }
    assert.deepEqual((await save()).statusFields, [
      'resetCountdown',
      'resetTime',
      'permission',
      'connection',
      'quota',
      'context',
      'git',
      'effort',
      'model',
    ])
  }))

test('交互、阅读与终端开关逐项反向切换，恢复默认不预先写入', () => {
  const personal = {
    revision: 2,
    settings: {
      mutedSessions: [
        { target: 'east', threadId: 'shared' },
        { target: 'gone', threadId: 'old' },
      ],
    },
  }
  return settings(
    async ({ dialog, show, choose, save, menu }) => {
      await show()
      await choose('交互')
      const exceptions = dialog.locator('summary').filter({ hasText: '管理勿扰会话' })
      await exceptions.click()
      const muted = dialog.locator('details').filter({ hasText: '管理勿扰会话' })
      // CHECK sys-mutes
      assert.equal(await button(muted, '取消勿扰').count(), 2)
      assert.match(await muted.innerText(), /项目 A/)
      await button(muted, '取消勿扰').last().click()
      await exceptions.press('Enter')
      assert.equal(await muted.evaluate((el) => el.open), false)
      const mode = field(dialog, '待处理交互')
      const sync = field(dialog, '跨设备同步阅读进度')
      const render = field(dialog, '完整渲染已加载消息（辅助阅读）')
      for (const state of [false, true]) {
        await choose('交互')
        await mode.selectOption({ label: state ? '全局前置（默认）' : '会话内' })
        await sync.setChecked(state)
        await render.setChecked(!state)
        await choose('终端')
        await field(dialog, '系统粘贴前提示').setChecked(state)
        await field(dialog, '粘贴后自动回车').setChecked(state)
        const body = await save()
        // CHECK sys-options
        assert.deepEqual(
          [
            body.autoInteractionPopup,
            body.syncReading,
            body.renderAllMessages,
            body.confirmSystemPaste,
            body.terminalPasteEnter,
          ],
          [state, state, !state, state, state],
        )
        assert.deepEqual(body.mutedSessions, [{ target: 'east', threadId: 'shared' }])
      }
      await button(dialog, '恢复默认').click()
      // CHECK sys-default
      assert.equal(personal.revision, 4)
      await gone(dialog.getByText('已保存', { exact: true }))
      const defaults = await save()
      assert.deepEqual(
        [
          defaults.theme,
          defaults.chatWidth,
          defaults.mutedSessions,
          defaults.pushFollowsPopup,
          defaults.statusFields.length,
        ],
        ['dark', 90, [], false, 9],
      )
      assert.deepEqual(
        ['railPinned', 'width', 'sessionSort'].filter((key) => key in defaults),
        [],
      )
      await menu.click()
    },
    { terminal: true, personal },
  )
})

test('不同步旧面板，读取等待、并发保存和返回后改动不会误示已保存', () =>
  settings(async ({ p, dialog, menu, choose }) => {
    let read, release
    const holdRead = new Promise((resolve) => (read = resolve))
    const holdWrite = new Promise((resolve) => (release = resolve))
    let writes = 0
    await p.route('**/appearance', async (r) => {
      if (r.request().method() === 'PUT') {
        writes++
        if (writes === 1) await holdWrite
        else return r.fulfill({ status: writes === 2 ? 409 : 403, json: { detail: 'fixture refused' } })
      } else await holdRead
      await r.fallback()
    })
    await menu.click()
    // CHECK sys-loading
    await dialog.getByText('正在读取设置…').waitFor()
    read()
    await choose('外观')
    const save = button(dialog, '保存设置')
    const response = p.waitForResponse(
      (r) => r.url().endsWith('/appearance') && r.request().method() === 'PUT',
    )
    await save.click()
    // CHECK sys-saving
    assert.ok(await save.isDisabled())
    await field(dialog, '正文宽度百分比').fill('67')
    release()
    await response
    await dialog.getByRole('button', { name: '保存设置', disabled: false }).waitFor()
    // CHECK sys-save-edited
    assert.equal(await dialog.getByText('已保存', { exact: true }).count(), 0)
    await save.click()
    // CHECK sys-conflict
    await dialog.getByRole('alert').filter({ hasText: '其他设备已修改设置' }).waitFor()
    await save.click()
    // CHECK sys-save-error
    await dialog.getByRole('alert').filter({ hasText: '个人设置未确认保存' }).waitFor()
    assert.equal(writes, 3)
  }))

test('保存提示 2.5 秒后消失，后续编辑会立即撤销上一条提示', () =>
  settings(async ({ p, dialog, show, save }) => {
    await show()
    await save()
    // CHECK sys-saved
    await gone(dialog.getByText('已保存', { exact: true }))
    await save()
    await field(dialog, '正文宽度百分比').fill('70')
    await tick(p)
    assert.equal(await dialog.getByText('已保存', { exact: true }).count(), 0)
  }))
