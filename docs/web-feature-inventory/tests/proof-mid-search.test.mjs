import { readFile } from 'node:fs/promises'
import { assert, active, button, field, focused, test } from './harness.mjs'
import { gone, tick, workbench } from './workbench.mjs'

const more = (p) => button(p, '当前会话更多操作')
const menu = async (p, name) => {
  await more(p).click()
  await button(p, '展开全部操作').click()
  await button(p.getByRole('dialog', { name: '会话管理' }), name).click()
}

test('independent close buttons restore the menu, reset matches and discard incomplete history', () =>
  workbench(async ({ page: p, open, chat }) => {
    const query = field(p, '查找已加载消息')
    const region = p.getByRole('region', { name: '会话内查找' })
    const status = region.getByRole('status')
    const dates = [Date.UTC(2022, 2, 14, 13), Date.UTC(2022, 2, 14, 14)]
    const matches = Array.from({ length: 19 }, (_, i) => ({
      itemId: 'remote' + i,
      turnId: 'row' + i,
      role: i % 2 ? 'assistant' : 'user',
      startedAtMs: dates[i % 2],
      excerpt: '仅供搜索的片段 ' + i,
    }))
    await p.route('**/targets/east/threads/shared/history-search', (r) =>
      r.fulfill({
        json: {
          matches,
          scanned: 74,
          partialCount: 4,
          nextCursor: null,
          limitReached: false,
        },
      }),
    )
    await open()
    await chat.getByText('项目 A 最近消息', { exact: true }).waitFor()
    await menu(p, '查找消息')
    await active(query)
    // CHECK proof-mid-search-empty
    assert.equal(await status.innerText(), '查找消息')
    for (const name of ['上一个匹配', '下一个匹配', '搜索更早历史'])
      assert.ok(await button(region, name).isDisabled())
    await query.fill('最近消息')
    await chat.locator('.message-match').waitFor()
    const older = button(region, '搜索更早历史')
    await older.click()
    const dialog = p.getByRole('dialog', { name: '搜索会话历史' })
    await button(dialog, '开始搜索').click()
    const rows = dialog.getByRole('article')
    await rows.last().waitFor()
    // CHECK proof-mid-history-metadata
    assert.deepEqual(
      await rows.locator('p').allTextContents(),
      matches.map((m) => m.excerpt),
    )
    assert.match(await rows.nth(0).innerText(), /^你\s/)
    assert.match(await rows.nth(1).innerText(), /^Codex\s/)
    for (let i = 0; i < 2; i++)
      assert.equal(
        await rows.nth(i).locator('time').getAttribute('datetime'),
        new Date(dates[i]).toISOString(),
      )
    assert.match(
      await dialog.getByRole('status').innerText(),
      /已扫描 74 项，匹配 19 条 · 已结束。.*4 项过长/s,
    )
    const scroll = await dialog.evaluate((el) => {
      const area = [el.querySelector('.history-search-results'), el.querySelector('.dialog-body')].find(
        (x) => getComputedStyle(x).overflowY === 'auto' && x.scrollHeight > x.clientHeight,
      )
      if (!area) return false
      area.scrollTop = area.scrollHeight
      return area.scrollTop > 0
    })
    assert.ok(scroll)
    assert.equal(await button(dialog, '当前聊天页无此匹配').count(), matches.length)
    await button(dialog, '关闭历史搜索').click()
    await gone(dialog)
    await tick(p)
    // CHECK proof-mid-history-close
    assert.ok(await focused(older))
    assert.equal(await query.inputValue(), '最近消息')
    assert.equal(await chat.locator('.message-match').count(), 1)
    await button(region, '关闭消息查找').click()
    await gone(region)
    await tick(p)
    // CHECK proof-mid-search-close
    assert.ok(await focused(more(p)))
    assert.equal(await chat.locator('.message-match').count(), 0)
    await menu(p, '查找消息')
    await active(query)
    assert.equal(await query.inputValue(), '')
    assert.equal(await status.innerText(), '查找消息')
    await query.press('Escape')
    await menu(p, '会话详情')
    const details = p.getByRole('dialog', { name: '会话详情' })
    await button(details, '关闭会话详情').click()
    await gone(details)
    await tick(p)
    // CHECK proof-mid-details-close
    assert.ok(await focused(more(p)))
  }))

test('accepted export contains only the loaded turn and revokes its temporary object URL', () =>
  workbench(async ({ page: p, open, chat }) => {
    const requested = []
    await p.route('**/targets/east/threads/shared/transcript?*', (r) => {
      const query = new URL(r.request().url()).searchParams
      requested.push(query.get('cursor'))
      return r.fulfill({
        json: {
          targetId: 'east',
          epoch: 'east-epoch',
          threadId: 'shared',
          turns: [
            {
              id: 'in-memory',
              status: 'completed',
              items: [{ id: 'loaded', type: 'agentMessage', text: '导出这一条' }],
            },
          ],
          nextCursor: 'older',
        },
      })
    })
    await open()
    await chat.getByText('导出这一条', { exact: true }).waitFor()
    await menu(p, '会话详情')
    const details = p.getByRole('dialog', { name: '会话详情' })
    await p.evaluate(() => {
      const create = URL.createObjectURL.bind(URL),
        revoke = URL.revokeObjectURL.bind(URL)
      window.exportLifecycle = []
      URL.createObjectURL = (blob) => {
        const id = create(blob)
        if (blob.type === 'application/json') {
          window.exportTarget = id
          exportLifecycle.push(['create', performance.now()])
        }
        return id
      }
      URL.revokeObjectURL = (id) => {
        if (id === window.exportTarget) exportLifecycle.push(['revoke', performance.now()])
        revoke(id)
      }
    })
    p.once('dialog', (d) => d.accept())
    const ready = p.waitForEvent('download')
    await button(details, '导出已加载消息').click()
    const file = await ready
    const data = JSON.parse(await readFile(await file.path(), 'utf8'))
    // CHECK proof-mid-download
    assert.deepEqual(
      [file.suggestedFilename(), data.threadId, data.title, data.scope],
      ['codex-rc-shared.json', 'shared', '项目 A', 'loaded-view'],
    )
    assert.deepEqual(
      data.turns.map((t) => [t.id, t.items.map((i) => [i.id, i.text])]),
      [['in-memory', [['loaded', '导出这一条']]]],
    )
    assert.ok(requested.every((cursor) => cursor === null))
    await p.waitForFunction(() => exportLifecycle.length === 2)
    const [created, revoked] = await p.evaluate(() => exportLifecycle)
    assert.deepEqual([created[0], revoked[0]], ['create', 'revoke'])
    assert.ok(revoked[1] - created[1] >= 990)
  }))
