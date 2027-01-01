// Loaded only inside the private browser lab. No observed text or browser data is persisted.
import assert from 'node:assert/strict'
import { appendFileSync } from 'node:fs'
import { getCallSites } from 'node:util'
import { setTimeout as delay } from 'node:timers/promises'

function check(id, actual, expected = true) {
  assert.match(id, /^W\d{2}-\d{3}$/)
  assert.deepStrictEqual(actual, expected, id)
  const line = getCallSites(2)[1].lineNumber
  appendFileSync(new URL('../conditions.jsonl', import.meta.url), JSON.stringify({ id, line }) + '\n')
}

const text = async (element) => (await element.innerText()).trim().replace(/\s+/g, ' ')

export async function startup(page, link) {
  check(
    'W01-025',
    [await text(page.getByRole('status')), await link.isVisible()],
    ['工作台资源未加载，请重新加载。', true],
  )
}

export async function advanced(form, summary, key, open) {
  const id = {
    Enter: open ? 'W05-082' : 'W05-083',
    Space: open ? 'W05-084' : 'W05-085',
    tap: open ? 'W05-089' : 'W05-090',
  }[key]
  const fields = await Promise.all(
    ['SSH 端口', '连接名称'].map((name) => form.getByLabel(name, { exact: true }).isVisible()),
  )
  check(id, [await summary.evaluate((el) => el.closest('details').open), ...fields], [open, open, open])
}

export async function connecting(box, progress) {
  const [id, label] = {
    waiting: ['W06-051', '等待设备上线'],
    checking: ['W06-052', 'SSH 已连接，正在检查 Codex'],
    starting: ['W06-053', '正在启动 Codex'],
    null: ['W06-055', '正在连接'],
  }[progress]
  check(id, await text(box.locator('.connection-detail-state[data-state=connecting]')), label)
}

export async function recovering(box) {
  check('W06-054', await text(box.locator('.connection-detail-state[data-state=connecting]')), '正在自动恢复')
  check(
    'W06-061',
    await text(box.getByRole('status').filter({ hasText: /此前验证/ })),
    '正在使用此前验证并保存的凭据恢复连接。',
  )
}

export async function manual(box) {
  check(
    'W06-060',
    [
      await text(box.getByRole('status').filter({ hasText: /已手动断开/ })),
      (await text(box)).includes('正在自动恢复'),
    ],
    ['已手动断开，请手动连接。', false],
  )
}

export async function diagnostics(box, key, open) {
  const id = {
    Enter: open ? 'W06-147' : 'W06-148',
    Space: open ? 'W06-149' : 'W06-150',
    tap: 'W06-144',
  }[key]
  const details = box.locator('.connection-diagnostics')
  check(
    id,
    [
      await details.locator('summary').isVisible(),
      await details.locator('dl').isVisible(),
      await box.isVisible(),
    ],
    [true, open, true],
  )
}

// Read the declared cancellation duration in the event's own microtask, before the reset timer.
// Assert the final position separately after settlement to avoid using wall-clock CI latency.
export async function captureCancel(page) {
  await page.evaluate(() => {
    window.addEventListener(
      'touchcancel',
      () => {
        const root = document.querySelector('.workspace[data-swipe]')
        window.cancelPreview = [
          root.style.getPropertyValue('--slide-time'),
          root.style.getPropertyValue('--swipe'),
        ]
      },
      { once: true },
    )
  })
}

export async function cancelled(page, input, menu) {
  const state = await page.evaluate(() => {
    const frame = document.querySelector('.workspace')
    return [
      window.cancelPreview,
      frame.hasAttribute('data-swipe'),
      frame.style.getPropertyValue('--swipe'),
      Math.abs(document.querySelector('.chat').getBoundingClientRect().left) < 2,
    ]
  })
  check(
    'W07-044',
    [state, await menu.count(), await input.inputValue()],
    [[['160ms', '0'], false, '', true], 0, '手势草稿'],
  )
}

export async function viewport(page) {
  check(
    'W07-065',
    await page.evaluate(() => {
      const v = visualViewport
      const rail = document.querySelector('.rail-drawer').getBoundingClientRect()
      const menu = document.querySelector('.account-popup').getBoundingClientRect()
      const within = (rect) =>
        rect.width > 0 &&
        rect.height > 0 &&
        rect.left >= v.offsetLeft - 1 &&
        rect.right <= v.offsetLeft + v.width + 1 &&
        rect.top >= v.offsetTop - 1 &&
        rect.bottom <= v.offsetTop + v.height + 1
      return (
        v.scale === 1.25 && within(rail) && within(menu) && menu.left >= rail.left && menu.right <= rail.right
      )
    }),
  )
}

export async function switched(settings, connections) {
  check('W07-085', [await settings.count(), await connections.isVisible()], [0, true])
}

export async function selectedFilter(panel, filter, value) {
  check(
    value === 'east' ? 'W09-073' : 'W09-072',
    [await panel.count(), await filter.inputValue()],
    [0, value],
  )
}

export async function preferenceTimeout(p, row) {
  check(
    'W09-100',
    [await row.isVisible(), await p.getByText('east · 会话偏好读取超时', { exact: true }).isVisible()],
    [true, true],
  )
}

async function relation(id, dialog, session, status, title) {
  const row = dialog.locator('li').filter({ has: dialog.page().getByText(session, { exact: true }) })
  check(
    id,
    [
      await text(row.locator('code')),
      await text(row.locator('.muted')),
      await row.locator('strong').allTextContents(),
      await row.getByRole('checkbox').count(),
    ],
    [session, status, title ? [title] : [], 0],
  )
}

export async function related(p) {
  await relation('W10-108', p.locator('body'), 'main', '当前会话 · 已加载 · 空闲')
  await relation('W10-111', p.locator('body'), 'desc', '派生会话 · 运行中')
}

export async function linked(dialog) {
  await relation('W10-109', dialog, 'side-1', '附属会话 · 已加载 · 空闲', '合成侧聊')
  await relation('W10-110', dialog, 'fork-1', '分支会话 · 运行中')
}

export async function skipped(result) {
  const skipped = result.locator('li').filter({ hasText: '批量跳过' })
  check(
    'W10-158',
    [
      await text(skipped),
      await skipped.locator('code').count(),
      /已跳过 1/.test(await text(result.getByRole('status'))),
    ],
    ['批量跳过 · 已跳过', 0, true],
  )
}

export async function historical(input) {
  check('W14-170', (await input.isVisible()) && (await input.isEditable()))
}

export async function disabled(p) {
  check(
    'W18-299',
    [
      await p.getByText('正在提交…', { exact: true }).isVisible(),
      await p.getByRole('button', { name: '关闭待处理交互' }).isDisabled(),
    ],
    [true, true],
  )
}

const near = (a, b) => Math.abs(a.x - b.x) < 2 && Math.abs(a.y - b.y) < 2

export async function childKey(plan, original) {
  check(
    'W19-036',
    near(await plan.boundingBox(), original) &&
      (await plan.evaluate((el) => el.contains(document.activeElement) && document.activeElement !== el)),
  )
}

export async function stationary(plan, original) {
  const untouched = await plan.evaluate((el) => {
    const header = el.querySelector('.dialog-header')
    header.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, isPrimary: false }))
    return el.onpointermove === null && el.onlostpointercapture === null
  })
  check('W19-029', near(await plan.boundingBox(), original) && untouched)
}

export async function released(plan, original) {
  await plan.press('Home')
  const mouse = plan.page().mouse
  const { x, y, height } = await plan.locator('.dialog-header').boundingBox()
  await mouse.move(x + 30, y + height / 2)
  await mouse.down()
  assert.ok(
    await plan.evaluate((el) => {
      el.dispatchEvent(new PointerEvent('lostpointercapture', { pointerId: 99999 }))
      return typeof el.onpointermove === 'function' && typeof el.onlostpointercapture === 'function'
    }),
  )
  await mouse.move(x - 60, y + height / 2 + 14)
  const end = await plan.boundingBox()
  await mouse.up()
  await mouse.move(x, y)
  check(
    'W19-030',
    end.x < original.x - 70 &&
      near(await plan.boundingBox(), end) &&
      (await plan.evaluate((el) => !el.onpointermove && !el.onlostpointercapture)),
  )
}

export async function keyboardHeight(panel) {
  const limits = await panel.evaluate((el) => {
    const layer = el.closest('.plan-layer')
    const style = document.documentElement.style
    const normal = getComputedStyle(layer).maxHeight
    style.setProperty('--app-height', '190px')
    const low = getComputedStyle(layer).maxHeight
    style.setProperty('--app-height', '430px')
    return [normal, low]
  })
  check('W19-039', limits, ['248px', '72px'])
}

export async function backdrop(p, panel, name) {
  check(
    name === '任务目标' ? 'W19-068' : 'W19-069',
    [await panel.count(), await p.getByRole('button', { name: '当前会话更多操作' }).isVisible()],
    [0, true],
  )
}

export async function children(panel, supported) {
  const message = supported
    ? '暂无子智能体。分派任务后可查看状态和只读对话。'
    : '当前后台无法提供子智能体信息。'
  check(supported ? 'W19-078' : 'W19-077', await text(panel.locator('.progress-body')), message)
}

export async function emptyChild(panel) {
  check(
    'W19-096',
    [
      await panel.locator('article').count(),
      await panel.getByRole('status').count(),
      await panel.getByText('暂无可显示的消息', { exact: true }).isVisible(),
    ],
    [0, 0, true],
  )
}

export async function failedChild(panel) {
  check(
    'W19-098',
    await panel
      .locator('section:has(>article) > article .task-text, section:has(>article) > p.error')
      .allTextContents(),
    ['整理样本', '答复', '合成轮次失败'],
  )
}

export async function child(panel, reads, name) {
  const [id, threadId] = {
    未知者: ['W19-092', 'unknown'],
    异常者: ['W19-091', 'error'],
    未来者: ['W19-093', 'latest'],
  }[name]
  check(
    id,
    [
      reads.at(-1),
      await panel.getByText('只读对话', { exact: true }).isVisible(),
      await panel.locator('article, textarea, input').count(),
      await panel.getByRole('alert').count(),
    ],
    [[threadId, null], true, 0, threadId === 'unknown' ? 1 : 0],
  )
}

export async function observeCopy(p) {
  await p.evaluate(() => {
    const sample = document.querySelector('.task-sample')
    const run = document.execCommand
    document.addEventListener(
      'click',
      () => {
        const selection = getSelection()
        selection.selectAllChildren(sample)
        window.beforeCopy = document.activeElement
      },
      { capture: true, once: true },
    )
    document.execCommand = (command) => {
      const field = document.activeElement
      window.copyField = field
      window.copyVerified =
        field instanceof HTMLTextAreaElement &&
        field.readOnly &&
        field.value === sample.textContent &&
        field.selectionStart === 0 &&
        field.selectionEnd === field.value.length
      return run(command)
    }
  })
}

export async function copied(p) {
  check(
    'W19-168',
    await p.evaluate(
      () =>
        window.copyVerified &&
        !window.copyField.isConnected &&
        document.activeElement === window.beforeCopy &&
        getSelection().toString() === document.querySelector('.task-sample').innerText &&
        document.body.innerText.includes('已复制，请回到对话粘贴。'),
    ),
  )
}

export async function goalStatus(p, status, label) {
  const id = {
    blocked: 'W19-201',
    complete: 'W19-202',
    usageLimited: 'W19-203',
    budgetLimited: 'W19-204',
    null: 'W19-205',
    future: 'W19-206',
  }[status]
  check(id, await text(p.locator('.task-card .task-status')), label)
}

export async function goalExecution(p, update) {
  if (update.status === 'systemError')
    check('W19-210', /正在核对会话执行状态/.test(await text(p.locator('.task-card [role=status]'))))
}

export async function changedGoal(p) {
  check(
    'W19-290',
    [
      await text(p.locator('.task-card .task-text')),
      /尚未确认目标正在执行/.test(await text(p.locator('.task-card [role=status]'))),
      await p.getByText(/已发送一次启动消息/).count(),
    ],
    ['第三方更改', true, 0],
  )
}

const intro = '这条会话的其他客户端也会切到 Plan。直接发消息讨论，确认方案后再开始开发。'
export async function firstPlan(p, mode) {
  assert.ok((await mode.isChecked()) && (await p.getByText(intro).isVisible()))
}

export async function dismissPlan(p, mode) {
  check('W19-328', [await mode.isChecked(), await p.getByText(intro).count()], [true, 0])
}

export async function nextPlan(p, mode, switching) {
  check(
    'W19-327',
    [
      await mode.isChecked(),
      await p.getByText(intro).count(),
      switching.writes.map((x) => x.collaborationMode),
    ],
    [true, 0, ['plan', 'default', 'plan']],
  )
}

export async function rejectedMode(p, mode, switching) {
  check(
    'W19-334',
    [
      await mode.isChecked(),
      switching.writes.length,
      await p.getByText('未切换模式，请核对是否有活跃目标或待处理的交互。').first().isVisible(),
    ],
    [false, 1, true],
  )
}

const action = (p, name) => p.getByRole('button', { name, exact: true })

export async function closedTool(p, withThread, key, fixture) {
  const id = (
    withThread
      ? { click: 'W19-365', tap: 'W19-366', Enter: 'W19-367', Space: 'W19-368' }
      : { click: 'W19-399', tap: 'W19-400', Enter: 'W19-401', Space: 'W19-402' }
  )[key]
  check(
    id,
    [
      await p.locator('.plan-tool').evaluate((el) => el.open),
      await p.locator('.tool-content').isVisible(),
      await action(p, '确认关闭').count(),
      fixture.writes.length,
    ],
    [false, false, 0, 0],
  )
}

export async function invalidTool(p) {
  assert.equal(await action(p, '关闭计划工具').count(), 0)
  assert.ok(await action(p, '重试读取设置').isEnabled())
}

export async function retryTool(p, withThread, fixture) {
  if (withThread)
    check(
      'W19-369',
      [
        fixture.reads,
        fixture.writes.length,
        await action(p, '重试读取设置').count(),
        await action(p, '关闭计划工具').isEnabled(),
        (await text(p.locator('.tool-content'))).includes('已开启（继承）'),
      ],
      [Array(7).fill('tool'), 0, 0, true, true],
    )
}

export async function reviewTool(p, withThread, waiting, inherited) {
  const id = withThread ? (inherited ? 'W19-388' : 'W19-390') : inherited ? 'W19-422' : 'W19-424'
  const value = inherited ? '未单独设置' : '已关闭'
  check(
    id,
    [
      await text(p.locator('.tool-content code')),
      await action(p, '已核对配置').isEnabled(),
      (await text(p.locator('.tool-content'))).includes('当前账号配置' + value + '。核对后可再次修改。'),
    ],
    [waiting, true, true],
  )
}

export async function unavailableTool(p, override, fixture) {
  if (override.state === 'unavailable')
    check(
      'W19-441',
      [
        fixture.writes.length,
        await action(p, '确认应用').count(),
        await p.getByText('暂时无法核对会话，请稍后重试。', { exact: true }).isVisible(),
      ],
      [0, 0, true],
    )
}

export async function rejectedTool(p, fixture) {
  check(
    'W19-454',
    [
      await action(p, '确认应用').count(),
      await action(p, '应用到原会话').isEnabled(),
      await p.getByText('未能暂停订阅，请重新核对会话。', { exact: true }).isVisible(),
      fixture.writes.length,
    ],
    [0, true, true, fixture.refused ? 1 : 2],
  )
}

export async function conflictDraft(p, summary) {
  check(
    'W19-480',
    [
      await summary.evaluate((el) => el.closest('details').open),
      await p.getByText('预览中的修改', { exact: true }).isVisible(),
    ],
    [true, true],
  )
}

export async function offline(group) {
  check(
    'W20-010',
    [
      await group.getByText('连接不可用', { exact: true }).isVisible(),
      await group.getByText(/Git|额度/).count(),
    ],
    [true, 0],
  )
}

export async function dragQuota(panel, title, trigger) {
  if (title === '账户额度')
    check(
      'W20-123',
      [
        await panel.isVisible(),
        await panel.getByRole('heading', { name: title }).isVisible(),
        /75%/.test(await text(trigger)),
      ],
      [true, true, true],
    )
}

export async function tappedQuota(panel, title, trigger, writes) {
  if (title === '账户额度')
    check(
      'W20-122',
      [await panel.count(), await trigger.isVisible(), /75%/.test(await text(trigger)), writes.length],
      [0, true, true, 0],
    )
}

const blocked = (...items) => Promise.all(items.map((item) => item.isDisabled()))

export async function modelFailure({ dialog, model, profile, applyModel, applyProfile }) {
  check(
    'W20-133',
    [
      await blocked(model, profile, applyModel, applyProfile),
      await profile.inputValue(),
      await text(dialog.getByRole('alert')),
    ],
    [[true, false, true, false], 'limited', 'models读取失败'],
  )
}

export async function profileFailure({ dialog, model, profile, applyModel, applyProfile }) {
  check(
    'W20-134',
    [
      await blocked(model, profile, applyModel, applyProfile),
      await dialog.getByText('profiles读取失败', { exact: true }).isVisible(),
    ],
    [[false, true, false, true], true],
  )
}

export async function bothFailed({ dialog, model, profile, applyModel, applyProfile }) {
  check(
    'W20-135',
    [
      await blocked(model, profile, applyModel, applyProfile),
      await dialog.locator('.error').allTextContents(),
    ],
    [
      [true, true, true, true],
      ['模型目录不可用。', '权限模式不可用。'],
    ],
  )
  check('W20-177', await dialog.getByText('当前权限模式：未知', { exact: true }).isVisible())
}

export async function emptyCatalog({ model, profile, applyModel, applyProfile }) {
  check(
    'W20-136',
    [
      await blocked(model, profile, applyModel, applyProfile),
      await model.inputValue(),
      await model.locator('option:checked:disabled').count(),
      (await model.locator('option:checked').textContent()).trim(),
    ],
    [[true, true, true, true], 'base', 1, 'base（目录未提供）'],
  )
}

export async function pending({ applyModel, applyProfile, fast }, warning, muted) {
  check(
    muted ? 'W20-188' : 'W20-187',
    [
      await blocked(applyModel, applyProfile, fast),
      await warning.isVisible(),
      await warning.page().evaluate(() => window.writes.length),
    ],
    [[true, true, true], !muted, 0],
  )
}

export async function modelLayout(dialog) {
  check(
    'W20-139',
    await dialog.evaluate((el) => {
      const bounds = el.getBoundingClientRect()
      const controls = [...el.querySelectorAll('select')]
      return (
        controls.length === 3 &&
        bounds.left >= -1 &&
        bounds.right <= innerWidth + 1 &&
        bounds.width <= parseFloat(getComputedStyle(document.documentElement).fontSize) * 30 + 1 &&
        controls.every(
          (item) =>
            getComputedStyle(item).fontSize === '16px' &&
            Math.abs(item.offsetWidth - item.parentElement.clientWidth) < 2,
        )
      )
    }),
  )
}

export async function unavailableSettings(dialog, writes, closes) {
  check(
    'W20-212',
    [await text(dialog.getByRole('alert')), writes.length, closes.length],
    ['设置接口不可用。', 0, 0],
  )
}

export async function quota(p, state, writes) {
  if (state === 'ready') return
  const waiting = state === 'waiting'
  const message = p
    .locator('.composer')
    .getByRole('status')
    .filter({ hasText: /当前额度已用完|暂时无法核对额度/ })
  check(
    waiting ? 'W20-126' : 'W20-127',
    [await text(message), writes.length],
    [waiting ? '当前额度已用完，发送新消息可能仍会失败。' : '暂时无法核对额度。', 0],
  )
}

export async function historyChanged(p, panel, id) {
  check(
    'W21-008',
    [
      await panel.count(),
      await p.locator('.chat-heading').getByText('辅助项目', { exact: true }).isVisible(),
      (await text(p.locator('.chat'))).includes(id),
    ],
    [0, true, false],
  )
}

// Exercise automatic fallback with an intercepted ready frame, without a PTY or SSH host.
export function defaultDirectory(terminal, ready, openReady) {
  return terminal(
    async (ctx) => {
      await openReady(ctx)
      const rows = ctx.panel.locator('.xterm-rows')
      await rows.filter({ hasText: '会话工作目录不存在' }).waitFor()
      check(
        'W23-069',
        [
          await ctx.panel.getByText('起始目录 /fixture', { exact: true }).isVisible(),
          (await rows.textContent()).includes('会话工作目录不存在，已使用账号默认目录 /fixture'),
          ctx.openFrames().map((frame) => frame.defaultDirectory),
        ],
        [true, true, [false]],
      )
    },
    {},
    (ws, frame) => {
      if (frame.type === 'open') ready(ws, { cwd: '/fixture', directoryIssue: '会话工作目录不存在' })
    },
  )
}

export async function temporary(panel) {
  check(
    'W23-067',
    (await panel.locator('.xterm-rows').textContent()).includes('该设备不支持断线保持，断网后终端会断开。'),
  )
}

async function delivered(ready) {
  // Playwright's routeWebSocket receives frames asynchronously after DOM updates.
  for (let n = 0; n < 100 && !ready(); n++) await delay(10)
  assert.ok(ready(), 'Expected an intercepted terminal frame')
}

export async function idleWarning({ panel, p, binary }) {
  const notice = panel.getByText('一分钟后将因无输入断开', { exact: true })
  assert.ok(await notice.isVisible())
  await panel.locator('.xterm-helper-textarea').focus()
  await p.keyboard.type('z')
  await notice.waitFor({ state: 'hidden' })
  await delivered(() => binary.length > 0)
  check('W23-078', [await notice.count(), Buffer.concat(binary).toString()], [0, 'z'])
}

export async function disconnect(ctx, ready) {
  await delivered(() => ctx.messages.some((frame) => frame.type === 'close'))
  const frames = ctx.messages.map((msg) => msg.type)
  check(
    ready ? 'W23-126' : 'W23-123',
    [await ctx.panel.count(), frames.includes('end'), frames.includes('close'), ctx.openFrames().length],
    [0, false, true, ready ? 2 : 1],
  )
}

export async function inventory({ panel, openFrames }) {
  check(
    'W23-090',
    [
      await panel.locator('details').evaluate((el) => el.open),
      openFrames().length,
      await text(panel.locator('.inventory-rows small')),
    ],
    [true, 2, '仅显示前台活动。空闲不表示后台任务已完成。'],
  )
}

export async function terminalState(summary, state) {
  const [id, label] = {
    unknown: ['W23-077', '状态未知'],
    active: ['W23-075', '运行中'],
    idle: ['W23-076', '前台空闲'],
  }[state]
  const status = await text(summary)
  check(
    id,
    ['状态未知', '运行中', '前台空闲'].filter((word) => status.includes(word)),
    [label],
  )
}

export async function terminalEnded(summary, ctx) {
  check(
    'W23-056',
    [
      await summary.count(),
      await ctx.p.locator('.chat-heading').getByText('项目 A', { exact: true }).count(),
      ctx.openFrames().length,
    ],
    [0, 1, 1],
  )
}

export async function inspectTimeout(panel, refresh) {
  check(
    'W23-094',
    [
      await refresh.isEnabled(),
      await text(panel.locator('summary')),
      (await panel.locator('.inventory-rows').textContent()).includes('终端 1 · 前台空闲'),
    ],
    [true, '状态未知，已保留上次记录。', true],
  )
}

export async function noSelection(panel, area, binary) {
  check(
    'W23-233',
    [
      await panel.getByText('请先选中要复制的内容', { exact: true }).isVisible(),
      await area.evaluate((el) => el.readOnly && el.selectionStart === el.selectionEnd),
      (await area.inputValue()).includes('hello first\nsecond'),
      binary.length,
    ],
    [true, true, true, 0],
  )
}

export async function pasteRejected(panel, binary, empty) {
  const message = empty ? '剪贴板中没有文本。' : '剪贴板不可用，请使用系统复制或粘贴。'
  check(
    empty ? 'W23-208' : 'W23-209',
    [
      await panel.getByText(message, { exact: true }).isVisible(),
      await action(panel, '粘贴').isEnabled(),
      binary.length,
    ],
    [true, true, 0],
  )
}

const draftWidth = new WeakMap()
const widthInput = (dialog) => dialog.getByLabel('正文宽度百分比', { exact: true })

export async function editDraft(dialog, choose) {
  await choose('外观')
  const field = widthInput(dialog)
  const value = await field.inputValue()
  draftWidth.set(dialog, value)
  await field.fill(value === '67' ? '68' : '67')
  assert.notEqual(await field.inputValue(), value)
}

export async function settingsReopened(dialog, menu) {
  check(
    'W24-003',
    [await menu.getAttribute('aria-expanded'), await widthInput(dialog).inputValue()],
    ['true', draftWidth.get(dialog)],
  )
}

export async function closedSettings(dialog, menu) {
  check('W24-018', [await dialog.count(), await menu.getAttribute('aria-expanded')], [0, 'false'])
}

export async function settingsLoading(dialog) {
  assert.equal(await text(dialog.getByRole('status')), '正在读取设置…')
  assert.equal(await action(dialog, '保存设置').count(), 0)
}

export async function settingsLoaded(dialog, writes) {
  check(
    'W24-013',
    [
      await dialog.getByText('正在读取设置…').count(),
      await widthInput(dialog).isVisible(),
      await action(dialog, '保存设置').isEnabled(),
      writes,
    ],
    [0, true, true, 0],
  )
}

export async function settingsFailed(dialog, writes) {
  check(
    'W24-105',
    [await text(dialog.getByRole('alert')), writes, await widthInput(dialog).inputValue()],
    ['个人设置未确认保存，请重新打开设置核对。', 3, '67'],
  )
}

const disabledNotifications = new WeakMap()

export async function traceDisable(p) {
  const writes = []
  disabledNotifications.set(p, writes)
  p.on('request', (req) => {
    if (req.method() === 'PUT' && new URL(req.url()).pathname === '/api/v2/notifications')
      writes.push(req.postDataJSON().subscription === null)
  })
}

export async function disabledPush(p, on) {
  check(
    'W24-258',
    [
      disabledNotifications.get(p),
      await on.isDisabled(),
      await p.evaluate(() => window.trace.filter((item) => item !== 'registration')),
    ],
    [[true], true, []],
  )
}

export async function reprompted(page) {
  const steps = await page.trace()
  check(
    'W24-241',
    [
      steps.filter((s) => s === 'prompt').length,
      steps.at(-1),
      page.history.at(-1).method,
      !!page.history.at(-1).data?.subscription,
      await page.off.isEnabled(),
    ],
    [2, 'subscribe', 'PUT', true, true],
  )
}

export async function testChannel(send, remove) {
  check(
    'W24-278',
    [await send.isVisible(), await send.isEnabled(), await remove.isVisible()],
    [true, true, true],
  )
}

export async function unmountedPush(p, trace) {
  check('W24-263', [trace, await p.locator('.channels').count()], [['registration', 'get'], 0])
}

export async function notificationLayout(panel) {
  check(
    'W24-229',
    await panel.evaluate((el) => {
      const field = el.querySelector('input')
      const rows = [...el.querySelectorAll('.channel')]
      const hints = [...el.querySelectorAll('small')]
      return (
        rows.length > 0 &&
        hints.length > 0 &&
        rows.every((r) => getComputedStyle(r).flexWrap === 'wrap') &&
        hints.every((h) => getComputedStyle(h).overflowWrap === 'anywhere') &&
        Math.abs(field.offsetWidth - field.parentElement.clientWidth) < 2 &&
        getComputedStyle(field).fontSize === '16px' &&
        [...el.querySelectorAll('button')].every((b) => b.offsetHeight >= 38) &&
        el.scrollWidth <= el.clientWidth + 1
      )
    }),
  )
}

export async function mute(panel, categories) {
  check(
    'W24-293',
    [
      await panel.getByText('勿扰会话始终不推送。', { exact: true }).isVisible(),
      await Promise.all(categories.map((field) => field.isChecked())),
    ],
    [true, [true, true, true, true]],
  )
}

export function assetInstall(calls) {
  check('W24-357', calls, [
    ['fetch', '/', 'no-store'],
    ['put', '/'],
  ])
}

export function assetOffline(calls, stored) {
  check('W24-392', [calls.at(-1), stored.has('/assets/a.js')], [['fetch', '/assets/a.js', undefined], false])
}

export async function noWorker(p, login, mode) {
  check(
    mode === 'insecure' ? 'W24-348' : 'W24-349',
    [
      await login.isVisible(),
      await p.evaluate(() => [!!window.tried, 'serviceWorker' in navigator, location.pathname]),
    ],
    [true, [false, mode === 'insecure', '/login']],
  )
}

export async function guideHidden(rail) {
  assert.equal(await rail.getAttribute('aria-expanded'), 'false')
}

export async function guideReopened(panel, rail) {
  check(
    'W24-468',
    [await rail.getAttribute('aria-expanded'), await text(panel.getByRole('tab', { selected: true }))],
    ['true', 'Linux 平台'],
  )
}

export async function watchEscape(p) {
  await p.evaluate(() => {
    window.addEventListener('keydown', (event) => {
      if (event.key === 'Escape') window.escapedPastPanel = true
    })
  })
}

export async function guideEscaped(panel, rail) {
  check(
    'W24-473',
    [
      await panel.count(),
      await rail.getAttribute('aria-expanded'),
      await panel.page().evaluate(() => !!window.escapedPastPanel),
    ],
    [0, 'false', false],
  )
}

export async function guideDismissed(panel, trigger, mobile) {
  check(
    mobile ? 'W24-475' : 'W24-474',
    [
      await panel.count(),
      await trigger.isVisible(),
      await panel.page().locator('.workspace-panel-scrim:visible').count(),
    ],
    [0, true, 0],
  )
}

export async function versionToggle(dialog, trigger, reads) {
  check(
    'W24-593',
    [
      await dialog.count(),
      await trigger.getAttribute('aria-expanded'),
      reads.filter((path) => path.endsWith('/admin/updates')).length,
    ],
    [0, 'false', 0],
  )
}

export async function versionDismissed(dialog, trigger, mobile) {
  check(
    mobile ? 'W24-598' : 'W24-597',
    [
      await dialog.count(),
      await trigger.isVisible(),
      await dialog.page().locator('.version-panel:visible').count(),
    ],
    [0, true, 0],
  )
}

const localTime = (page) => page.evaluate(() => new Date(1700000000000).toLocaleString().replace(/\s+/g, ' '))

export async function versionBuild(box, stable) {
  const channel = stable ? '稳定版' : '含预发布版'
  const date = stable ? '上次检查 ' + (await localTime(box.page())) : '尚未检查'
  check(
    stable ? 'W24-603' : 'W24-604',
    await text(box.locator('p').filter({ hasText: 'aaaaaaaa' })),
    channel + ' · aaaaaaaa ' + date,
  )
}

export async function currentVersion(box) {
  check(
    'W24-609',
    [
      await box.getByText('已是最新版本', { exact: true }).isVisible(),
      await box.getByText('尚未检查').count(),
      await action(box, '开始更新').count(),
    ],
    [true, 0, 0],
  )
}

export async function notificationStrategy(p, strategy, period, confirm) {
  check(
    'W24-639',
    [
      await strategy.inputValue(),
      await period.inputValue(),
      await confirm.count(),
      await p.getByText('发现新版时显示红点，由管理员决定何时升级。', { exact: true }).isVisible(),
    ],
    ['notify', 'daily', 0, true],
  )
}

export async function policyDate(p, checked) {
  const message = p.getByRole('status').filter({ hasText: /尚未检查|已是最新版本/ })
  check(
    checked ? 'W24-624' : 'W24-625',
    await text(message),
    checked ? '已是最新版本 · 上次检查 ' + (await localTime(p)) : '尚未检查',
  )
}

export async function sharedPolicy(p) {
  check(
    'W24-631',
    (await text(p.getByText(/自动检查 GitHub 和本地签名包/))).replace(/\s/g, ''),
    '自动检查GitHub和本地签名包。策略对整台服务器生效。',
  )
}
