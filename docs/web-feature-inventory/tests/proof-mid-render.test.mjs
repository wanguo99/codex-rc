import { active, assert, button, component, mount, patch, test } from './harness.mjs'
import { gone, phone, tick } from './workbench.mjs'
import { mountPlan } from './refresh-plan-mount.mjs'
test('W13 悬停三处时间不展开，单点和两端时间用完整的时区名称', async (t) => {
  const p = await component(t, { timezoneId: 'UTC' })
  const stamp = { startedAtMs: Date.UTC(2020, 7, 3, 1, 2, 3), completedAtMs: Date.UTC(2020, 7, 3, 1, 4, 5) }
  for (const type of ['userMessage', 'agentMessage', 'search']) {
    if (type === 'search') {
      await p.evaluate(async (dates) => {
        await window.mount('HistorySearchPanel.vue', {
          threadId: 'thread',
          initialQuery: '示例',
          connected: true,
          findLoaded: () => [],
          searchPage: async () => ({
            scanned: 1,
            partialCount: 0,
            nextCursor: null,
            matches: [{ turnId: 't', itemId: 'a', role: 'agent', excerpt: '示例', ...dates }],
          }),
        })
      }, stamp)
      await button(p, '开始搜索').click()
    } else
      await mount(p, 'ChatItem.vue', {
        item: {
          id: 't',
          type,
          text: '示例',
          ...stamp,
          ...(type === 'userMessage' ? { completedAtMs: stamp.startedAtMs } : {}),
        },
      })
    const clock = p.locator('.message-timestamp')
    await clock.hover()
    const title = await clock.getAttribute('title')
    // CHECK proof-mid-stamp-hover
    assert.match(title, /^开始：.*2020.*01:02:03/)
    assert.match(title, /(?:UTC|GMT)/)
    if (type === 'userMessage') assert.doesNotMatch(title, /完成/)
    else assert.match(title, / · 完成：.*01:04:05/)
    assert.equal(await clock.getAttribute('aria-label'), title)
    assert.equal(await clock.getAttribute('aria-expanded'), 'false')
    assert.equal(await p.locator('.timestamp-full').count(), 0)
  }
})

test('W13 回复完成后显示节选说明，字面行内代码不做数学或粗体解释', async (t) => {
  const p = await component(t)
  const quote = String.fromCharCode(96)
  const raw = '**保留** $x$'
  await p.evaluate(
    async (text) => {
      await window.mount('ChatItem.vue', {
        item: { type: 'agentMessage', status: 'inProgress', truncatedText: true, text },
        loadContent: async () => ({ text: '完整', nextOffset: null }),
      })
    },
    '前缀 ' + quote + raw + quote + ' 后缀',
  )
  const note = p.locator('.content-truncated small')
  assert.equal(await note.count(), 0)
  await p.evaluate(() => {
    props.item.status = 'completed'
  })
  // CHECK proof-mid-reply-excerpt
  assert.equal(await note.innerText(), '内容较长，当前为节选。')
  assert.ok(await button(p, '加载完整文本').isEnabled())
  const inline = p.locator('.markdown-body p > code')
  // CHECK proof-mid-inline-code
  assert.equal(await inline.innerText(), raw)
  assert.equal(await inline.locator('*').count(), 0)
  await button(p, '加载完整文本').click()
  await gone(note)
  assert.equal(await p.locator('.agent .bubble').innerText(), '完整')
})

test('W13 方案和目标四个富文本位置的代码、TSV、阅读快照与图表都取本段内容', async (t) => {
  const p = await component(t, phone)
  await p.evaluate(() => {
    window.copies = []
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: { writeText: async (value) => copies.push(value) },
    })
  })
  function rich(tag) {
    const row = (value) => '|' + Array(8).fill(value).join('|') + '|'
    return {
      revision: tag,
      text: [
        '# ' + tag,
        '~~~sql\nselect ' + tag + '\n~~~',
        [row('列'), row('---'), row(tag)].join('\n'),
        '~~~flowchart LR\nA[' + tag + '] --> B[完成]\n~~~',
      ].join('\n\n'),
    }
  }
  const thread = { attached: true, flags: [], status: 'idle' }
  const adoptedProposal = rich('计划采纳')
  const latest = p.locator('details').first()
  const adopted = p.locator('details').last()
  const verify = async (area, tag) => {
    await area.getByRole('heading', { name: tag }).waitFor()
    await button(area.locator('.code-block:not(:has(.flowchart-slot))'), '复制代码').click()
    // CHECK proof-mid-plan-code
    assert.equal(await p.evaluate(() => copies.at(-1)), 'select ' + tag + '\n')
    await button(area, '复制表格').click()
    // CHECK proof-mid-plan-tsv
    assert.equal(
      await p.evaluate(() => copies.at(-1)),
      ['列', tag].map((value) => Array(8).fill(value).join('\t')).join('\n'),
    )
    await button(area, '阅读表格').click()
    const table = p.getByRole('dialog', { name: '表格阅读' })
    // CHECK proof-mid-plan-table
    assert.equal(await table.locator('tbody td').first().innerText(), tag)
    assert.equal(await table.locator('tbody td').count(), 8)
    await button(table, '关闭表格阅读').click()
    await gone(table)
    const thumbnail = button(area, '放大查看流程图')
    await thumbnail.scrollIntoViewIfNeeded()
    await button(area, '源码').click()
    const source = 'A[' + tag + '] --> B[完成]\n'
    // CHECK proof-mid-plan-source
    assert.equal(await area.locator('.flowchart-slot ~ pre code').textContent(), source)
    assert.ok(await thumbnail.isHidden())
    await button(area, '复制流程图源码').click()
    // CHECK proof-mid-plan-graph-copy
    assert.equal(await p.evaluate(() => copies.at(-1)), source)
    await button(area, '预览').click()
    // CHECK proof-mid-plan-preview
    assert.ok(await thumbnail.isVisible())
    const reader = p.getByRole('dialog', { name: '流程图' })
    for (const opener of [button(area, '放大'), thumbnail]) {
      await opener.click()
      // CHECK proof-mid-plan-graph
      assert.match(await reader.locator('svg').textContent(), new RegExp(tag))
      await button(reader, '关闭流程图').click()
      await gone(reader)
      await active(opener)
    }
  }
  await mountPlan(p, {
    thread,
    busy: false,
    data: { proposal: rich('新方案'), adoptedProposal },
  })
  await verify(latest, '新方案')
  await patch(p, { data: { proposal: rich('上次方案'), proposalPending: true, adoptedProposal } })
  await verify(latest, '上次方案')
  await adopted.locator('summary').click()
  await verify(adopted, '计划采纳')
  await mount(p, 'workspace/TaskGoal.vue', {
    thread,
    busy: false,
    stale: false,
    objective: '',
    startBlocked: '',
    writable: false,
    planMode: false,
    data: {
      hasGoals: true,
      goal: { objective: '示例', status: 'paused' },
      adoptedProposal: rich('目标采纳'),
    },
  })
  await adopted.locator('summary').click()
  await verify(adopted, '目标采纳')
})

test('W13 滚轮在表格内保留表头，图表逐级缩放、还原和手调后的适应', async (t) => {
  const p = await component(t, { viewport: { width: 460, height: 500 } })
  const row = (value) => '|' + Array(24).fill(value).join('|') + '|'
  await mount(p, 'MessageContent.vue', {
    text: [row('标题'), row('---'), ...Array.from({ length: 40 }, (_, i) => row('行' + i))].join('\n'),
  })
  await button(p, '阅读表格').click()
  const region = p.locator('.table-reader-scroll')
  const header = region.locator('th').first()
  const top = (await header.boundingBox()).y
  await region.hover()
  await p.mouse.wheel(120, 140)
  await p.waitForFunction(() => document.querySelector('.table-reader-scroll').scrollTop > 0)
  // CHECK proof-mid-table-scroll
  assert.ok(Math.abs((await header.boundingBox()).y - top) < 2)
  assert.ok(
    await region.evaluate(
      (e) => e.clientHeight <= innerHeight * 0.58 + 1 && (e.scrollWidth <= e.clientWidth || e.scrollLeft > 0),
    ),
  )
  await button(p, '关闭表格阅读').click()
  await mount(p, 'MessageContent.vue', {
    text: '~~~flowchart LR\nA[第一步] --> B[第二步] --> C[第三步] --> D[第四步] --> E[第五步]\n~~~',
  })
  const opener = button(p, '放大')
  await opener.click()
  const dialog = p.getByRole('dialog', { name: '流程图' })
  const percent = dialog.locator('.zoom-reset')
  const scroll = dialog.locator('.chart-scroll')
  const canvas = scroll.locator('.chart-canvas')
  const width = async () => await canvas.evaluate((el) => parseFloat(el.style.width))
  await scroll.waitFor()
  await tick(p)
  const smallFit = await width()
  await percent.click()
  const natural = await width()
  // CHECK proof-mid-chart-reset
  assert.equal(await percent.innerText(), '100%')
  assert.ok(natural > smallFit)
  await button(dialog, '放大').click()
  // CHECK proof-mid-chart-plus
  assert.ok(Math.abs((await width()) - natural * 1.25) < 0.1)
  assert.equal(await percent.innerText(), '125%')
  await button(dialog, '缩小').click()
  // CHECK proof-mid-chart-minus
  assert.ok(Math.abs((await width()) - natural) < 0.1)
  assert.equal(await percent.innerText(), '100%')
  await scroll.evaluate((el) => {
    el.scrollLeft = 0
  })
  await scroll.hover()
  await p.mouse.wheel(100, 0)
  await p.waitForFunction(() => document.querySelector('.chart-scroll').scrollLeft > 0)
  // CHECK proof-mid-chart-wheel
  assert.equal(await scroll.evaluate((el) => getComputedStyle(el).overscrollBehavior), 'contain')
  await p.setViewportSize({ width: 960, height: 500 })
  await tick(p)
  // CHECK proof-mid-chart-manual
  assert.equal(await width(), natural)
  await button(dialog, '适应').click()
  await tick(p)
  // CHECK proof-mid-chart-fit
  assert.ok((await width()) > smallFit)
  assert.ok(await scroll.evaluate((el) => el.scrollWidth <= el.clientWidth + 1))
  await p.setViewportSize({ width: 460, height: 500 })
  await tick(p)
  assert.ok(Math.abs((await width()) - smallFit) < 1)
  await button(dialog, '关闭流程图').click()
  await gone(dialog)
  await active(opener)
})
